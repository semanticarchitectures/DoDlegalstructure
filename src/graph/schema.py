"""
Kuzu graph schema definition.

Mirrors the ontology from 01_ontology_schema.docx exactly.
Call init_graph() once to create the schema before loading any data.

Note: 'description' is a reserved word in Kuzu — use 'descr' throughout.
"""

from __future__ import annotations

import json
from pathlib import Path

import kuzu


# ---------------------------------------------------------------------------
# DDL
# ---------------------------------------------------------------------------

NODE_TABLES = [
    # Atomic unit of law — one node per addressable subsection
    """CREATE NODE TABLE IF NOT EXISTS StatutorySection(
        identifier       STRING,
        section_num      STRING,
        section_id_short STRING,
        heading          STRING,
        full_text        STRING,
        domain           STRING,
        priority         INT64,
        chapter_heading  STRING,
        subpart_heading  STRING,
        part_heading     STRING,
        subtitle_heading STRING,
        status           STRING DEFAULT 'active',
        effective_date   STRING DEFAULT '',
        superseded_date  STRING DEFAULT '',
        PRIMARY KEY(identifier)
    )""",

    # Persons, offices, bodies, or positions that can hold or exercise authority
    """CREATE NODE TABLE IF NOT EXISTS LegalEntity(
        entity_id   STRING,
        name        STRING,
        entity_type STRING,
        descr       STRING DEFAULT '',
        PRIMARY KEY(entity_id)
    )""",

    # Reified authority grant — one per distinct statutory grant
    """CREATE NODE TABLE IF NOT EXISTS AuthorityGrant(
        grant_id             STRING,
        section_identifier   STRING,
        grantor              STRING,
        grantee              STRING,
        authority_text       STRING,
        modal_verb           STRING,
        delegable            STRING DEFAULT 'null',
        conditions_json      STRING DEFAULT '[]',
        thresholds_json      STRING DEFAULT '[]',
        functions_json       STRING DEFAULT '[]',
        waivable             BOOLEAN DEFAULT false,
        waiver_authority     STRING DEFAULT '',
        notwithstanding      BOOLEAN DEFAULT false,
        confidence           STRING,
        effective_date       STRING DEFAULT '',
        superseded_date      STRING DEFAULT '',
        notes                STRING DEFAULT '',
        PRIMARY KEY(grant_id)
    )""",

    # Typed function taxonomy — what authority is exercised over
    """CREATE NODE TABLE IF NOT EXISTS Function(
        function_id        STRING,
        name               STRING,
        descr              STRING DEFAULT '',
        domain             STRING,
        parent_function_id STRING DEFAULT '',
        chapter_ref        STRING DEFAULT '',
        deprecated_date    STRING DEFAULT '',
        PRIMARY KEY(function_id)
    )""",

    # Instantiated DoD organizations with statutory basis
    """CREATE NODE TABLE IF NOT EXISTS Organization(
        org_id          STRING,
        name            STRING,
        statutory_basis STRING DEFAULT '',
        entity_id       STRING DEFAULT '',
        PRIMARY KEY(org_id)
    )""",
]

REL_TABLES = [
    # Authority flow edges
    "CREATE REL TABLE IF NOT EXISTS GRANTS(FROM StatutorySection TO AuthorityGrant)",
    "CREATE REL TABLE IF NOT EXISTS GRANTED_TO(FROM AuthorityGrant TO LegalEntity)",
    "CREATE REL TABLE IF NOT EXISTS OVER(FROM AuthorityGrant TO Function)",
    "CREATE REL TABLE IF NOT EXISTS DELEGATED_TO(FROM AuthorityGrant TO LegalEntity, explicit BOOLEAN)",
    "CREATE REL TABLE IF NOT EXISTS NOTWITHSTANDING(FROM AuthorityGrant TO AuthorityGrant)",

    # Structural edges
    "CREATE REL TABLE IF NOT EXISTS REPORTS_TO(FROM LegalEntity TO LegalEntity, section_identifier STRING)",
    "CREATE REL TABLE IF NOT EXISTS CROSS_REFERENCES(FROM StatutorySection TO StatutorySection, reference_type STRING, ctx STRING)",
    "CREATE REL TABLE IF NOT EXISTS IMPLEMENTS(FROM StatutorySection TO StatutorySection, confidence STRING)",
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def init_graph(db_path: str | Path) -> kuzu.Database:
    """
    Initialize a Kuzu database at db_path and create all node/rel tables.
    Safe to call on an existing database — uses IF NOT EXISTS.
    """
    db = kuzu.Database(str(db_path))
    conn = kuzu.Connection(db)
    for ddl in NODE_TABLES + REL_TABLES:
        conn.execute(ddl)
    conn.close()
    return db


def seed_entities(db_path: str | Path, entities_json: str | Path) -> int:
    """Load pre-seeded LegalEntity nodes. Returns count inserted."""
    entities = json.loads(Path(entities_json).read_text())
    db = kuzu.Database(str(db_path))
    conn = kuzu.Connection(db)
    inserted = 0
    for e in entities:
        try:
            # Check if entity already exists
            result = conn.execute(
                "MATCH (n:LegalEntity {entity_id: $eid}) RETURN count(n)",
                {"eid": e["entity_id"]},
            )
            count = result.get_next()[0] if result.has_next() else 0
            if count == 0:
                conn.execute(
                    "CREATE (n:LegalEntity {entity_id: $eid, name: $nm, entity_type: $et, descr: $descr})",
                    {
                        "eid": e["entity_id"],
                        "nm": e["name"],
                        "et": e["entity_type"],
                        "descr": e.get("description", ""),
                    },
                )
            inserted += 1
        except Exception as ex:
            print(f"  Warning seeding entity {e.get('entity_id')}: {ex}")
    conn.close()
    return inserted


def seed_functions(db_path: str | Path, vocab_json: str | Path) -> int:
    """Load Function nodes from the controlled vocabulary. Returns count inserted."""
    vocab = json.loads(Path(vocab_json).read_text())
    db = kuzu.Database(str(db_path))
    conn = kuzu.Connection(db)
    inserted = 0
    for f in vocab:
        try:
            result = conn.execute(
                "MATCH (n:Function {function_id: $fid}) RETURN count(n)",
                {"fid": f["function_id"]},
            )
            count = result.get_next()[0] if result.has_next() else 0
            if count == 0:
                conn.execute(
                    "CREATE (n:Function {function_id: $fid, name: $nm, descr: $descr, "
                    "domain: $domain, parent_function_id: $parent, chapter_ref: $chref})",
                    {
                        "fid": f["function_id"],
                        "nm": f["name"],
                        "descr": f.get("description", ""),
                        "domain": f["domain"],
                        "parent": f.get("parent_function_id", ""),
                        "chref": f.get("chapter_ref", ""),
                    },
                )
            inserted += 1
        except Exception as ex:
            print(f"  Warning seeding function {f.get('function_id')}: {ex}")
    conn.close()
    return inserted
