# DoD Legal Structure Agent

A knowledge graph and AI agent for the structure and authority chains of the Department of Defense under US Code Title 10 (Armed Forces).

## What It Does

Parses the full Title 10 XML corpus, extracts statutory authority grants, delegations, and organizational relationships using Claude, loads them into a property graph database (Kuzu), and exposes the result as a conversational agent for answering questions about DoD acquisition authority, command structure, and statutory basis.

**Primary use cases:**
- Who has statutory authority to approve a Major Defense Acquisition Program milestone?
- What is the Nunn-McCurdy breach notification chain?
- What authority does USD(A&S) hold vs. the Service Secretaries for contract approval?
- Is a given authority delegable, and under what conditions?

---

## Current Progress

*Last updated: 2026-02-23*

### Extraction coverage

| Domain | Priority | Total subsections | Staged | Loaded to graph | % complete |
|--------|----------|:-----------------:|:------:|:---------------:|:----------:|
| ACQ — Acquisition | 1 | 2,136 | 300 | 90 | 14% |
| OPS — Operations/Command | 2 | 6,936 | 0 | 0 | 0% |
| ORG — Organization | 3 | 2,245 | 0 | 0 | 0% |
| PERS — Personnel *(excluded)* | 0 | 173 | — | — | — |
| **Total (prioritized)** | | **11,317** | **300** | **90** | **3%** |

### Staging area breakdown (ACQ)

| Status | Count |
|--------|------:|
| Clean extractions | 177 |
| Needs human review (delegability null, etc.) | 122 |
| Errors (credit/rate-limit — awaiting re-run) | 1 |
| **Total staged** | **300** |

### Graph state

| Node / Edge type | Count |
|------------------|------:|
| StatutorySection nodes | 90 |
| AuthorityGrant nodes | 50 |
| LegalEntity nodes | 43 |
| Function nodes | 56 |
| CROSS_REFERENCES edges | 66 |

**What's answerable now:** ACQ-domain questions about competition/sole-source authority (§§ 3151–3224), SECDEF and CAPE mandatory obligations, HEAD_OF_AGENCY procurement duties, and pricing regulation requirements.

**What's not yet in the graph:** Org hierarchy (PRESIDENT→SECDEF chain), command authority, all OPS/ORG sections, remainder of ACQ sections.

---

## Architecture

```
usc10.xml (Title 10, USLM format)
    │
    ▼
src/parser/uslm_parser.py       ← Parses XML into ParsedSubsection objects
    │
    ▼
src/pipeline/extractor.py       ← Two-pass LLM extraction via Claude API
    │  Pass 1: SectionClassification
    │  Pass 2: AuthorityGrant / Delegation / CrossReference / etc.
    ▼
data/staging/                   ← JSON staging area (one file per subsection)
    │
    ▼
src/graph/loader.py             ← Integrity checks → Kuzu graph promotion
    │
    ▼
data/dod_legal.db               ← Kuzu property graph database
    │
    ▼
src/agent/chatbot.py            ← Terminal chatbot (Claude + graph queries)
```

### Domain Priority

Extraction is prioritized by statutory domain:

| Priority | Domain | Source |
|----------|--------|--------|
| 1 | **ACQ** — Acquisition | Subtitle A Part V (all 9 subparts) + Service procurement parts |
| 2 | **OPS** — Operations/Organization | Subtitle A Parts I & VI |
| 3 | **ORG** — Other organization | Remaining organizational parts |
| 0 | **PERS** — Personnel *(excluded)* | All personnel/training/pay parts |

### Graph Schema

**Node types:** `StatutorySection`, `LegalEntity`, `AuthorityGrant`, `Function`, `Organization`

**Edge types:** `GRANTS`, `GRANTED_TO`, `OVER`, `DELEGATED_TO`, `REPORTS_TO`, `CROSS_REFERENCES`, `NOTWITHSTANDING`, `IMPLEMENTS`

**Key design decisions (from ontology):**
- `delegable` is three-state: `True` / `False` / `null` (statutory silence) — never collapsed to boolean
- `SECRETARY_CONCERNED` is a virtual entity resolved at query time
- `notwithstanding` edges create priority overrides in the reasoning engine
- All nodes carry `effective_date` / `superseded_date` for temporal queries

---

## Design Documents

| File | Contents |
|------|----------|
| `01_ontology_schema.docx` | Full knowledge graph ontology — 7 node types, 13+ edge types, integrity rules |
| `02_function_vocabulary.docx` | Controlled function taxonomy (`ACQ.MDAP.*`, `OPS.COMMAND.*`, etc.) |
| `03_extraction_schemas.docx` | 9 Pydantic extraction schemas + hard case handling rules |

---

## Setup

### Requirements

- Python 3.10+
- An [Anthropic API key](https://console.anthropic.com)
- `usc10.xml` placed at `/Users/kevinkelly/Downloads/usc10.xml` (or update `XML_PATH` in `config.py`)

### Install

```bash
pip install -r requirements.txt
```

### One-time graph initialization

```bash
python run_pipeline.py init-graph
```

This creates the Kuzu schema and seeds 42 pre-defined legal entities and 56 function vocabulary nodes.

---

## Running the Pipeline

### 1. Parse (inspect corpus stats, no API calls)

```bash
# Show subsection counts by domain
python run_pipeline.py parse

# Test parse of ACQ + OPS sections
python run_pipeline.py parse --min-priority 1 --max-priority 2
```

### 2. Extract (calls Claude API)

```bash
export ANTHROPIC_API_KEY=sk-ant-...

# Extract ACQ sections (priority 1) — recommended starting point
python run_pipeline.py extract --priority 1

# Test run: first 20 sections only
python run_pipeline.py extract --priority 1 --limit 20

# Dry run (parse only, no API calls)
python run_pipeline.py extract --priority 1 --limit 20 --dry-run
```

Extraction is **resumable** — already-staged sections are skipped automatically.

### 3. Load into graph

```bash
python run_pipeline.py load
```

### 4. Check progress

```bash
python run_pipeline.py stats
```

### 5. Chat

```bash
python run_pipeline.py chat
```

---

## Cost Estimate

Using `claude-sonnet-4-6` with two API calls per subsection:

| Scope | Subsections | Approx. Cost |
|-------|------------|-------------|
| ACQ only (priority 1) | 2,136 | ~$15–25 |
| ACQ + OPS (priority 1–2) | 9,072 | ~$60–90 |
| Full corpus (priority 1–3) | 11,317 | ~$75–110 |

Prompt caching on repeated system prompts reduces cost by ~40% after the first batch.

---

## Project Structure

```
DoDlegalstructure/
├── config.py                    # Paths, model, concurrency settings
├── requirements.txt
├── run_pipeline.py              # CLI entry point
├── data/
│   ├── seed_entities.json       # 42 pre-seeded LegalEntity nodes
│   ├── function_vocab.json      # 56 function IDs (ACQ.*, OPS.*, PERS.*)
│   ├── staging/                 # Extraction output (gitignored)
│   └── dod_legal.db            # Kuzu graph (gitignored)
└── src/
    ├── parser/
    │   └── uslm_parser.py       # USLM XML → ParsedSubsection
    ├── schemas/
    │   ├── base.py              # ModalVerb, Threshold, CitationRef, etc.
    │   ├── classification.py    # Schema 1: SectionClassification
    │   ├── authority_grant.py   # Schema 2: AuthorityGrantExtraction
    │   ├── delegation.py        # Schema 3: DelegationExtraction
    │   ├── definition.py        # Schema 5: DefinitionExtraction
    │   ├── cross_reference.py   # Schema 8: CrossReferenceExtraction
    │   ├── prohibition.py       # Schema 7: ProhibitionExtraction
    │   └── envelope.py          # Master extraction envelope
    ├── graph/
    │   ├── schema.py            # Kuzu DDL + seed functions
    │   └── loader.py            # Integrity checks → graph promotion
    ├── pipeline/
    │   ├── staging.py           # Read/write JSON staging area
    │   └── extractor.py         # Async two-pass Claude extraction
    └── agent/
        └── chatbot.py           # Terminal chatbot interface
```

---

## Source Corpus

| File | Description |
|------|-------------|
| `usc10.xml` | Title 10 USC in USLM (United States Legislative Markup) format, publication `119-73not60` |
| `usc10@119-73not60.pdf` | Same corpus in PDF format (reference) |

**Corpus stats:**
- 6 Subtitles → 27 Parts → 10 Subparts → 341 Chapters → 4,164 Sections → **17,420 Subsections**
- Subtitle A Part V (Acquisition) contains 9 subparts covering all of defense acquisition law

---

## Function Vocabulary

Function IDs follow hierarchical dot-notation: `DOMAIN.SUBDOMAIN.FUNCTION`

**Key ACQ functions:**
- `ACQ.MDAP.MDA` — Milestone Decision Authority
- `ACQ.MDAP.ACAT` — Acquisition Category designation
- `ACQ.MDAP.NUNN_MCCURDY` — Nunn-McCurdy breach procedures
- `ACQ.CONTRACTS.COMPETITION` — Competition requirements
- `ACQ.RDT_E` — Research, Development, Test & Evaluation
- `ACQ.INDUSTRIAL.BASE` — Defense industrial base

**Key OPS functions:**
- `OPS.COMMAND.COMBATANT` — Combatant command authority
- `OPS.DEPLOYMENT.APPROVAL` — Force deployment approval
- `OPS.JOINT.PLANNING` — Joint operational planning
