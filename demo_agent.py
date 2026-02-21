#!/usr/bin/env python3
"""
DoD Legal Structure — Agent Demo

Shows how Claude uses the Kuzu graph as a tool to answer legal/authority questions.
The agent has three graph tools it can call:
  - query_authority_chain   who holds authority over a function/topic
  - query_grants_for_entity what a specific entity is authorized to do
  - query_competition_exceptions when non-competitive procurement is allowed
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import anthropic
import kuzu
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax

console = Console()
DB_PATH = Path(__file__).parent / "data" / "dod_legal.db"

# ---------------------------------------------------------------------------
# Graph query functions (called by tool dispatcher)
# ---------------------------------------------------------------------------

def _rows(result) -> list[dict]:
    cols = result.get_column_names()
    rows = []
    while result.has_next():
        row = result.get_next()
        rows.append(dict(zip(cols, row)))
    return rows


def query_authority_chain(conn: kuzu.Connection, function_id: str, modal_verb: str | None) -> list[dict]:
    """Who holds authority over a given function_id?"""
    cypher = """
        MATCH (s:StatutorySection)-[:GRANTS]->(g:AuthorityGrant)-[:GRANTED_TO]->(e:LegalEntity),
              (g)-[:OVER]->(f:Function)
        WHERE f.function_id STARTS WITH $fid
        {modal_filter}
        RETURN s.identifier        AS section,
               g.modal_verb        AS modal,
               g.grantee           AS grantee,
               e.name              AS entity_name,
               f.function_id       AS function,
               g.delegable         AS delegable,
               g.authority_text    AS text
        ORDER BY g.modal_verb DESC
        LIMIT 20
    """.format(
        modal_filter="AND g.modal_verb = $modal" if modal_verb else ""
    )
    params = {"fid": function_id}
    if modal_verb:
        params["modal"] = modal_verb.upper()
    return _rows(conn.execute(cypher, params))


def query_grants_for_entity(conn: kuzu.Connection, entity_id: str) -> list[dict]:
    """What is a specific entity authorized (or required) to do?"""
    cypher = """
        MATCH (s:StatutorySection)-[:GRANTS]->(g:AuthorityGrant)-[:GRANTED_TO]->(e:LegalEntity),
              (g)-[:OVER]->(f:Function)
        WHERE e.entity_id = $eid
        RETURN s.identifier     AS section,
               g.modal_verb    AS modal,
               f.function_id   AS function,
               g.authority_text AS text,
               g.delegable     AS delegable,
               g.confidence    AS confidence
        ORDER BY g.modal_verb DESC, f.function_id
        LIMIT 25
    """
    return _rows(conn.execute(cypher, {"eid": entity_id}))


def query_competition_exceptions(conn: kuzu.Connection) -> list[dict]:
    """What exceptions to full-and-open competition exist?"""
    cypher = """
        MATCH (s:StatutorySection)-[:GRANTS]->(g:AuthorityGrant)-[:OVER]->(f:Function)
        WHERE (f.function_id CONTAINS 'COMPETITION' OR f.function_id CONTAINS 'SOLE_SOURCE'
               OR f.function_id CONTAINS 'CONTRACTS')
          AND g.modal_verb IN ['may', 'MAY']
        RETURN s.identifier     AS section,
               g.grantee        AS grantee,
               g.authority_text AS text,
               g.conditions_json AS conditions
        ORDER BY s.identifier
        LIMIT 20
    """
    return _rows(conn.execute(cypher, {}))


# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "query_authority_chain",
        "description": (
            "Find which DoD entities hold statutory authority over a given acquisition or "
            "operations function. Returns section citations, modal verbs (SHALL/MAY), "
            "grantee entity IDs, and authority text. "
            "Use function_id prefixes from the taxonomy: e.g. 'ACQ.CONTRACTS', 'ACQ.MDAP', "
            "'ACQ.CONTRACTS.COMPETITION', 'OPS.COMMAND'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "function_id": {
                    "type": "string",
                    "description": "Function taxonomy prefix to search, e.g. 'ACQ.CONTRACTS.COMPETITION'",
                },
                "modal_verb": {
                    "type": "string",
                    "enum": ["SHALL", "MAY", "MUST", "SHOULD"],
                    "description": "Optional: filter by obligation type",
                },
            },
            "required": ["function_id"],
        },
    },
    {
        "name": "query_grants_for_entity",
        "description": (
            "List all statutory authority grants held by a specific DoD entity. "
            "entity_id must be one of the known IDs: SECDEF, DEPSECDEF, USD_A_S, "
            "USD_RD_E, USD_POLICY, SECARMY, SECNAV, SECAF, CONGRESS, PRESIDENT, "
            "HEAD_OF_AGENCY, SECRETARY_CONCERNED, etc."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {
                    "type": "string",
                    "description": "The canonical entity ID, e.g. SECDEF",
                }
            },
            "required": ["entity_id"],
        },
    },
    {
        "name": "query_competition_exceptions",
        "description": (
            "Return all statutory exceptions to full-and-open competition in DoD procurement "
            "(sole-source, unusual urgency, national security, etc.)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
]

SYSTEM = """You are a DoD legal structure analyst with direct access to a knowledge graph
built from US Code Title 10 (Armed Forces). The graph contains statutory authority grants,
legal entities, and acquisition function taxonomy.

When answering questions:
1. ALWAYS call the relevant graph tool first — never answer from memory alone
2. Cite specific statutory sections (e.g. 10 U.S.C. § 3204(a)) from the results
3. Distinguish SHALL (mandatory) from MAY (permissive) — they have different legal meanings
4. If the graph returns no results, say so explicitly rather than extrapolating
5. Note confidence levels and delegability where present

You are precise, citation-grounded, and legally careful."""


def run_demo(questions: list[str]) -> None:
    db = kuzu.Database(str(DB_PATH))
    conn = kuzu.Connection(db)
    client = anthropic.Anthropic()

    for i, question in enumerate(questions, 1):
        console.rule(f"[bold cyan]Question {i}")
        console.print(Panel(question, style="cyan"))

        messages = [{"role": "user", "content": question}]

        # Agentic loop — may call tools multiple times
        while True:
            response = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=2048,
                system=SYSTEM,
                tools=TOOLS,
                messages=messages,
            )

            # Show any tool calls
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    console.print(f"\n[dim]🔍 Calling tool:[/dim] [yellow]{block.name}[/yellow]")
                    console.print(Syntax(json.dumps(block.input, indent=2), "json", theme="monokai"))

                    # Dispatch
                    try:
                        if block.name == "query_authority_chain":
                            data = query_authority_chain(conn, **block.input)
                        elif block.name == "query_grants_for_entity":
                            data = query_grants_for_entity(conn, **block.input)
                        elif block.name == "query_competition_exceptions":
                            data = query_competition_exceptions(conn)
                        else:
                            data = {"error": f"Unknown tool: {block.name}"}
                    except Exception as e:
                        data = {"error": str(e)}

                    console.print(f"[dim]→ {len(data) if isinstance(data, list) else 1} result(s)[/dim]")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(data),
                    })

            # Add assistant turn to history
            messages.append({"role": "assistant", "content": response.content})

            if tool_results:
                # Feed results back and loop for the next response
                messages.append({"role": "user", "content": tool_results})
            else:
                # No tool calls — print the final answer and stop
                for block in response.content:
                    if hasattr(block, "text"):
                        console.print()
                        console.print(Markdown(block.text))
                break

        console.print()


# ---------------------------------------------------------------------------
# Demo questions
# ---------------------------------------------------------------------------

DEMO_QUESTIONS = [
    "Who has the authority to use non-competitive procurement procedures under Title 10, and under what conditions?",
    "What is SECDEF required (SHALL) to do in the acquisition domain? Give me the statutory citations.",
    "Can the Secretary of Defense delegate sole-source contracting authority? What does the statute say?",
]

if __name__ == "__main__":
    questions = sys.argv[1:] if len(sys.argv) > 1 else DEMO_QUESTIONS
    run_demo(questions)
