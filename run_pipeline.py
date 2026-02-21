#!/usr/bin/env python3
"""
DoD Legal Structure Agent — Pipeline CLI

Usage:
  python run_pipeline.py parse [--min-priority 1] [--max-priority 2]
  python run_pipeline.py init-graph
  python run_pipeline.py extract [--priority 1] [--limit N] [--dry-run]
  python run_pipeline.py load [--dry-run]
  python run_pipeline.py stats
  python run_pipeline.py chat
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich import print as rprint

console = Console()


# ---------------------------------------------------------------------------
# Subcommand: parse
# ---------------------------------------------------------------------------

def cmd_parse(args):
    from config import XML_PATH
    from src.parser.uslm_parser import USLMParser

    console.rule("[bold]Parsing Title 10 XML")
    console.print(f"File: {XML_PATH}")

    parser = USLMParser(str(XML_PATH))

    # Stats across all domains
    all_stats = parser.stats()
    table = Table(title="Subsection counts by domain/priority")
    table.add_column("Domain", style="cyan")
    table.add_column("Count", justify="right")
    for key, count in sorted(all_stats.items()):
        table.add_row(key, str(count))
    console.print(table)

    # Parse the requested priority range
    min_p = args.min_priority
    max_p = args.max_priority
    console.print(f"\nParsing priority {min_p}–{max_p}...")
    sections = parser.parse(min_priority=min_p, max_priority=max_p)
    console.print(f"[green]✓ {len(sections)} subsections ready for extraction[/green]")

    # Show sample
    if sections:
        s = sections[0]
        console.rule("Sample subsection")
        console.print(f"[bold]Identifier:[/bold] {s.identifier}")
        console.print(f"[bold]Domain:[/bold] {s.domain}  Priority: {s.priority}")
        console.print(f"[bold]Text (first 300 chars):[/bold] {s.full_text[:300]}")


# ---------------------------------------------------------------------------
# Subcommand: init-graph
# ---------------------------------------------------------------------------

def cmd_init_graph(args):
    from config import GRAPH_DIR, SEED_ENTITIES_PATH, FUNCTION_VOCAB_PATH
    from src.graph.schema import init_graph, seed_entities, seed_functions

    console.rule("[bold]Initializing Kuzu Graph")
    # Kuzu creates its own directory — don't pre-create it
    GRAPH_DIR.parent.mkdir(parents=True, exist_ok=True)

    console.print(f"Database path: {GRAPH_DIR}")
    init_graph(GRAPH_DIR)
    console.print("[green]✓ Schema created[/green]")

    n_entities = seed_entities(GRAPH_DIR, SEED_ENTITIES_PATH)
    console.print(f"[green]✓ {n_entities} entities seeded[/green]")

    n_functions = seed_functions(GRAPH_DIR, FUNCTION_VOCAB_PATH)
    console.print(f"[green]✓ {n_functions} functions seeded[/green]")


# ---------------------------------------------------------------------------
# Subcommand: extract
# ---------------------------------------------------------------------------

def cmd_extract(args):
    from config import XML_PATH, GRAPH_DIR, STAGING_DIR, EXTRACTION_MODEL, MAX_CONCURRENT_EXTRACTIONS
    from src.parser.uslm_parser import USLMParser
    from src.pipeline.staging import StagingArea
    from src.pipeline.extractor import LLMExtractor

    console.rule("[bold]Running LLM Extraction")

    if not args.dry_run and not os.environ.get("ANTHROPIC_API_KEY"):
        console.print("[red]Error: ANTHROPIC_API_KEY environment variable not set[/red]")
        sys.exit(1)

    staging = StagingArea(STAGING_DIR)
    parser = USLMParser(str(XML_PATH))

    priority = args.priority
    sections = parser.parse(min_priority=priority, max_priority=priority)

    if args.limit:
        sections = sections[: args.limit]

    # Filter out already-staged
    remaining = [s for s in sections if not staging.is_processed(s.identifier)]
    already_done = len(sections) - len(remaining)

    console.print(f"Priority {priority} sections: {len(sections)}")
    console.print(f"Already staged: {already_done}  |  To process: {len(remaining)}")

    if args.dry_run:
        console.print("[yellow]Dry run — no API calls made[/yellow]")
        return

    if not remaining:
        console.print("[green]Nothing to do — all sections already staged.[/green]")
        return

    extractor = LLMExtractor(
        model=EXTRACTION_MODEL,
        max_concurrent=MAX_CONCURRENT_EXTRACTIONS,
        staging=staging,
    )

    processed = 0
    grants_found = 0

    def on_done(envelope):
        nonlocal processed, grants_found
        processed += 1
        grants_found += len(envelope.authority_grants)
        status = "[red]ERR[/red]" if envelope.error else "[green]OK[/green]"
        review = " [yellow]⚑ review[/yellow]" if envelope.review_required else ""
        console.print(
            f"  {status} {envelope.section_identifier} "
            f"({len(envelope.authority_grants)} grants){review}"
        )

    console.print(f"\nExtracting {len(remaining)} sections with {EXTRACTION_MODEL}...")

    asyncio.run(extractor.extract_all(remaining, progress_callback=on_done))

    console.rule("Done")
    console.print(f"[green]✓ Processed: {processed}  |  Authority grants found: {grants_found}[/green]")


# ---------------------------------------------------------------------------
# Subcommand: load
# ---------------------------------------------------------------------------

def cmd_load(args):
    from config import GRAPH_DIR, STAGING_DIR
    from src.graph.loader import GraphLoader

    console.rule("[bold]Loading Staged Extractions into Graph")

    loader = GraphLoader(GRAPH_DIR)
    results = loader.load_from_staging(STAGING_DIR, dry_run=args.dry_run)
    loader.close()

    total_grants = sum(r.get("authority_grants_written", 0) for r in results)
    errors = [r for r in results if "error" in r or r.get("skipped_fatal")]

    console.print(f"Envelopes processed: {len(results)}")
    console.print(f"Authority grants written: {total_grants}")
    if errors:
        console.print(f"[yellow]Envelopes with issues: {len(errors)}[/yellow]")
        for e in errors[:5]:
            console.print(f"  {e}")

    if args.dry_run:
        console.print("[yellow]Dry run — graph not modified[/yellow]")


# ---------------------------------------------------------------------------
# Subcommand: stats
# ---------------------------------------------------------------------------

def cmd_stats(args):
    from config import STAGING_DIR, GRAPH_DIR
    from src.pipeline.staging import StagingArea

    console.rule("[bold]Pipeline Statistics")

    staging = StagingArea(STAGING_DIR)
    s = staging.stats()

    table = Table(title="Staging Area")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row("Total staged", str(s["total_staged"]))
    table.add_row("With authority grants", str(s["with_authority_grants"]))
    table.add_row("Needs review", str(s["needs_review"]))
    table.add_row("Errors", str(s["errors"]))
    console.print(table)

    if s["by_domain"]:
        domain_table = Table(title="By Domain")
        domain_table.add_column("Domain")
        domain_table.add_column("Count", justify="right")
        for domain, count in sorted(s["by_domain"].items()):
            domain_table.add_row(domain, str(count))
        console.print(domain_table)

    # Graph stats if database exists (GRAPH_DIR is a file path for Kuzu)
    if GRAPH_DIR.exists():
        try:
            import kuzu
            db = kuzu.Database(str(GRAPH_DIR))
            conn = kuzu.Connection(db)
            for label, query in [
                ("StatutorySections", "MATCH (n:StatutorySection) RETURN count(n)"),
                ("LegalEntities",     "MATCH (n:LegalEntity) RETURN count(n)"),
                ("AuthorityGrants",   "MATCH (n:AuthorityGrant) RETURN count(n)"),
                ("Functions",         "MATCH (n:Function) RETURN count(n)"),
            ]:
                try:
                    result = conn.execute(query)
                    count = result.get_next()[0] if result.has_next() else 0
                    console.print(f"  Graph {label}: {count}")
                except Exception:
                    pass
            conn.close()
        except Exception as e:
            console.print(f"[yellow]Graph stats unavailable: {e}[/yellow]")


# ---------------------------------------------------------------------------
# Subcommand: chat (placeholder — full implementation is next phase)
# ---------------------------------------------------------------------------

def cmd_chat(args):
    from config import GRAPH_DIR, EXTRACTION_MODEL
    from src.agent.chatbot import run_chatbot

    if not os.environ.get("ANTHROPIC_API_KEY"):
        console.print("[red]Error: ANTHROPIC_API_KEY environment variable not set[/red]")
        sys.exit(1)

    run_chatbot(db_path=GRAPH_DIR, model=EXTRACTION_MODEL)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="DoD Legal Structure Agent — Pipeline CLI"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # parse
    p_parse = sub.add_parser("parse", help="Parse XML and show statistics")
    p_parse.add_argument("--min-priority", type=int, default=1)
    p_parse.add_argument("--max-priority", type=int, default=2)

    # init-graph
    sub.add_parser("init-graph", help="Initialize Kuzu schema and seed data")

    # extract
    p_extract = sub.add_parser("extract", help="Run LLM extraction")
    p_extract.add_argument("--priority", type=int, default=1, choices=[1, 2, 3],
                           help="Domain priority to process (1=ACQ, 2=OPS, 3=ORG)")
    p_extract.add_argument("--limit", type=int, default=None,
                           help="Max subsections to process (for testing)")
    p_extract.add_argument("--dry-run", action="store_true",
                           help="Parse only — no API calls")

    # load
    p_load = sub.add_parser("load", help="Load staged extractions into graph")
    p_load.add_argument("--dry-run", action="store_true")

    # stats
    sub.add_parser("stats", help="Show pipeline statistics")

    # chat
    sub.add_parser("chat", help="Launch interactive chatbot")

    args = parser.parse_args()

    dispatch = {
        "parse": cmd_parse,
        "init-graph": cmd_init_graph,
        "extract": cmd_extract,
        "load": cmd_load,
        "stats": cmd_stats,
        "chat": cmd_chat,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
