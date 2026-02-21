import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
STAGING_DIR = DATA_DIR / "staging"
GRAPH_DIR = DATA_DIR / "dod_legal.db"
FUNCTION_VOCAB_PATH = DATA_DIR / "function_vocab.json"
SEED_ENTITIES_PATH = DATA_DIR / "seed_entities.json"

XML_PATH = Path("/Users/kevinkelly/Downloads/usc10.xml")

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
EXTRACTION_MODEL = "claude-sonnet-4-6"
MAX_CONCURRENT_EXTRACTIONS = 3  # reduced to stay within 30k token/min rate limit

# Chapter/part/subpart heading keywords for domain classification.
# Matched case-insensitively against the combined heading context of a subsection.

ACQUISITION_KEYWORDS = {
    "acquisition", "procurement", "contract", "weapon system", "program management",
    "major defense", "milestone", "industrial base", "research and development",
    "research, development", "defense production", "subcontracting", "source selection",
    "performance of defense contracts", "cost or pricing", "earned value",
}

OPERATIONS_KEYWORDS = {
    "armed forces general", "armed forces abroad", "command", "combatant",
    "joint chiefs", "deployment", "security cooperation", "use of armed forces",
    "national security council", "war powers", "foreign countries",
}

# Headings strongly associated with personnel/pay/admin — lower priority.
PERSONNEL_KEYWORDS = {
    "personnel", "officer personnel", "enlisted", "promotion", "retirement",
    "pay and allowances", "compensation", "leave", "survivor benefit",
    "training", "appointment of officers", "separation", "discharge",
    "commissioning", "uniform", "military justice",
}

# Priority assignments: 1=ACQ, 2=OPS, 3=other/org, 0=excluded(personnel)
DOMAIN_PRIORITY = {
    "ACQ": 1,
    "OPS": 2,
    "ORG": 3,
    "OTHER": 3,
    "PERS": 0,
}
