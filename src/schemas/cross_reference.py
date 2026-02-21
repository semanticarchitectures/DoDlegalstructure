"""Schema 8: Cross-Reference Extraction.

Always extracted when contains_notwithstanding=True in the classification.
The reference_type field is critical — 'notwithstanding' references become
priority override edges in the graph that the reasoning engine treats differently.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from .base import CitationRef, ExtractionConfidence


class ReferenceType(str, Enum):
    NOTWITHSTANDING = "notwithstanding"        # override relationship — highest importance
    SUBJECT_TO = "subject_to"                  # subordination
    AS_DEFINED_IN = "as_defined_in"            # definitional dependency
    PURSUANT_TO = "pursuant_to"                # authority basis
    IN_ACCORDANCE_WITH = "in_accordance_with"  # compliance reference
    GENERAL = "general"                        # unclassified cross-reference


class CrossReferenceExtraction(BaseModel):
    section_identifier: str = Field(
        description="USLM identifier of the subsection containing the reference"
    )
    target_citation: CitationRef = Field(
        description="The referenced section/subsection"
    )
    reference_type: ReferenceType = Field(
        description=(
            "Type of reference. Use 'notwithstanding' for any clause beginning "
            "'Notwithstanding section X' — these create priority override relationships."
        )
    )
    context: str = Field(
        description="Verbatim clause containing the cross-reference"
    )
    confidence: ExtractionConfidence
    notes: Optional[str] = None
