"""Schema 1: Section Classification — applied to every subsection before extraction."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class SectionType(str, Enum):
    AUTHORITY_GRANT = "AUTHORITY_GRANT"
    DELEGATION = "DELEGATION"
    ORGANIZATIONAL = "ORGANIZATIONAL"
    DEFINITION = "DEFINITION"
    REPORTING_REQUIREMENT = "REPORTING_REQUIREMENT"
    PROHIBITION = "PROHIBITION"
    CROSS_REFERENCE_ONLY = "CROSS_REFERENCE_ONLY"
    PROCEDURAL = "PROCEDURAL"
    MISCELLANEOUS = "MISCELLANEOUS"


class SectionClassification(BaseModel):
    """
    Lightweight first-pass classification. Results determine which
    type-specific schemas are applied in the extraction pass.
    """
    section_identifier: str = Field(
        description="USLM identifier of the subsection, e.g. /us/usc/t10/s113/a"
    )
    section_types: list[SectionType] = Field(
        description="All applicable types. Most subsections have 1-2."
    )
    entities_mentioned: list[str] = Field(
        description=(
            "entity_ids from the controlled vocabulary that appear in this subsection. "
            "Use SECRETARY_CONCERNED for unresolved 'Secretary concerned' references."
        )
    )
    functions_mentioned: list[str] = Field(
        description=(
            "function_ids from the controlled vocabulary (e.g. ACQ.MDAP, ACQ.CONTRACTS). "
            "Use the most specific matching function_id available."
        )
    )
    contains_notwithstanding: bool = Field(
        description="True if the subsection begins with or contains a notwithstanding clause."
    )
    contains_cross_reference: bool = Field(
        description="True if the subsection contains any explicit cross-reference to another section."
    )
    extraction_priority: int = Field(
        ge=1, le=3,
        description=(
            "1=extract immediately (AUTHORITY_GRANT, DELEGATION with cross-cutting impact), "
            "2=extract in second pass, 3=extract last"
        )
    )
    notes: Optional[str] = Field(
        default=None,
        description="Brief note on any ambiguity or hard case encountered during classification."
    )
