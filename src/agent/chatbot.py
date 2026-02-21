"""
Simple terminal chatbot — next implementation phase.

Queries the Kuzu graph and uses Claude to answer questions about
DoD authority chains, acquisition authorities, and organizational structure.
"""

from __future__ import annotations

from pathlib import Path

import anthropic
import kuzu
from rich.console import Console
from rich.markdown import Markdown

console = Console()

_SYSTEM = """You are a DoD legal structure analyst with access to a knowledge graph
built from US Code Title 10 (Armed Forces). You answer questions about:
- Acquisition authority chains (who has authority to approve what)
- Delegation chains (who delegated what to whom)
- Statutory basis for DoD organizational structures
- Nunn-McCurdy breach procedures and MDAP oversight
- Contracting authority thresholds and competition requirements

You will be given structured query results from the knowledge graph. Reason from
those results to give precise, citation-grounded answers. When authority is unclear
or the graph has gaps, say so explicitly — never extrapolate beyond what the statute supports.
"""


def _query_graph(conn: kuzu.Connection, question: str) -> str:
    """
    Execute heuristic graph queries based on the question and return results as text.
    In a full implementation this would use a query planner LLM.
    """
    results = []

    # Always pull relevant authority grants
    try:
        r = conn.execute(
            """
            MATCH (s:StatutorySection)-[:GRANTS]->(g:AuthorityGrant)-[:OVER]->(f:Function)
            WHERE s.domain = 'ACQ'
            RETURN s.identifier, g.grantee, g.modal_verb, g.authority_text, f.function_id
            LIMIT 20
            """
        )
        rows = []
        while r.has_next():
            rows.append(r.get_next())
        if rows:
            results.append("Authority grants (ACQ domain, up to 20):")
            for row in rows:
                results.append(f"  {row[0]}: {row[1]} {row[2]} → {row[4]}: {row[3][:120]}")
    except Exception as e:
        results.append(f"(Graph query error: {e})")

    return "\n".join(results) if results else "(No graph data available yet — run extract and load first)"


def run_chatbot(db_path: Path, model: str = "claude-sonnet-4-6") -> None:
    console.rule("[bold cyan]DoD Legal Structure Agent")
    console.print("Type [bold]exit[/bold] or [bold]quit[/bold] to stop.\n")

    try:
        db = kuzu.Database(str(db_path))
        conn = kuzu.Connection(db)
        console.print("[green]✓ Connected to graph database[/green]\n")
    except Exception as e:
        console.print(f"[yellow]Warning: Could not connect to graph ({e}). Run init-graph first.[/yellow]")
        conn = None

    client = anthropic.Anthropic()
    history: list[dict] = []

    while True:
        try:
            question = console.input("[bold cyan]You:[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nGoodbye.")
            break

        if question.lower() in ("exit", "quit", "q"):
            console.print("Goodbye.")
            break

        if not question:
            continue

        # Pull relevant graph context
        graph_context = _query_graph(conn, question) if conn else "(Graph not connected)"

        # Build message with graph context
        user_content = f"""Question: {question}

Graph context:
{graph_context}
"""
        history.append({"role": "user", "content": user_content})

        try:
            response = client.messages.create(
                model=model,
                max_tokens=2048,
                system=_SYSTEM,
                messages=history,
            )
            answer = response.content[0].text
            history.append({"role": "assistant", "content": answer})
            console.print()
            console.print(Markdown(answer))
            console.print()
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            history.pop()  # Remove the failed message
