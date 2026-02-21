"""Shared value types used across all extraction schemas."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ModalVerb(str, Enum):
    SHALL = "shall"          # mandatory — strongest obligation
    MAY = "may"              # permissive — discretionary authority
    MUST = "must"            # mandatory alternative phrasing
    WILL = "will"            # future obligation (often in conditional chains)
    SHOULD = "should"        # directory (advisory, not mandatory)
    SHALL_NOT = "shall_not"  # mandatory prohibition
    MAY_NOT = "may_not"      # permissive prohibition


class ExtractionConfidence(str, Enum):
    HIGH = "high"      # auto-promote to graph
    MEDIUM = "medium"  # promote with flag
    LOW = "low"        # route to human review queue


class CitationRef(BaseModel):
    """A typed, machine-parseable reference to a legal citation."""
    title: str = Field(default="10", description="USC title number")
    section: str = Field(description="Section number, e.g. '2366a'")
    subsection: Optional[str] = Field(
        default=None,
        description="Subsection label, e.g. 'a' or 'a/1'",
    )
    context: Optional[str] = Field(
        default=None,
        description="Brief description of the referenced provision",
    )
    raw_text: Optional[str] = Field(
        default=None,
        description="Raw reference text as it appears in the statute",
    )


class Threshold(BaseModel):
    """A monetary, temporal, or quantitative limit on authority."""
    threshold_type: str = Field(
        description="One of: monetary, temporal, quantitative, personnel"
    )
    value: Optional[float] = Field(
        default=None,
        description="Numeric value (e.g. 500000000.0 for $500M)",
    )
    unit: Optional[str] = Field(
        default=None,
        description="Unit (e.g. 'USD', 'days', 'units', 'personnel')",
    )
    condition: Optional[str] = Field(
        default=None,
        description="Condition under which this threshold applies",
    )
    raw_text: str = Field(
        description="Verbatim threshold text from the statute"
    )
