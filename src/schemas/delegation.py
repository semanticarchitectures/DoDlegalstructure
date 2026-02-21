"""Schema 3: Delegation Extraction.

Records explicit statutory delegations — distinct from the delegable property
on AuthorityGrant, which records whether delegation is *permitted*. This schema
records actual delegations as they appear in statute.
"""

from typing import Optional

from pydantic import BaseModel, Field

from .base import CitationRef, ExtractionConfidence


class DelegationExtraction(BaseModel):
    section_identifier: str = Field(
        description="USLM identifier of the source subsection"
    )
    delegating_entity: str = Field(
        description="entity_id of who is delegating authority"
    )
    delegate_entity: str = Field(
        description="entity_id of who receives the delegated authority"
    )
    functions: list[str] = Field(
        description="function_ids being delegated"
    )
    conditions: list[str] = Field(
        default_factory=list,
        description="Conditions on the delegation"
    )
    is_sub_delegable: Optional[bool] = Field(
        default=None,
        description="Whether the delegate can further delegate. None = statutory silence."
    )
    parent_grant_section: Optional[str] = Field(
        default=None,
        description="Section identifier of the original authority grant being delegated, if known"
    )
    cross_references: list[CitationRef] = Field(
        default_factory=list,
    )
    statutory_text: str = Field(
        description="Verbatim delegation clause"
    )
    confidence: ExtractionConfidence
    notes: Optional[str] = None
