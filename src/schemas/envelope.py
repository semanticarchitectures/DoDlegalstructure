"""Master extraction envelope — one per subsection, written to staging."""

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field

from .authority_grant import AuthorityGrantExtraction
from .classification import SectionClassification
from .cross_reference import CrossReferenceExtraction
from .definition import DefinitionExtraction
from .delegation import DelegationExtraction
from .prohibition import ProhibitionExtraction


class ExtractionEnvelope(BaseModel):
    """
    Top-level container written to staging as a JSON document.
    Promoted to the production graph after integrity checks.
    """
    # Identity
    section_identifier: str
    section_num: str
    section_heading: Optional[str] = None
    chapter_heading: Optional[str] = None
    subpart_heading: Optional[str] = None
    part_heading: Optional[str] = None
    subtitle_heading: Optional[str] = None
    domain: str
    priority: int
    full_text: str

    # Processing metadata
    processed_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    model_used: str = ""

    # Results
    classification: Optional[SectionClassification] = None
    authority_grants: list[AuthorityGrantExtraction] = Field(default_factory=list)
    delegations: list[DelegationExtraction] = Field(default_factory=list)
    definitions: list[DefinitionExtraction] = Field(default_factory=list)
    cross_references: list[CrossReferenceExtraction] = Field(default_factory=list)
    prohibitions: list[ProhibitionExtraction] = Field(default_factory=list)

    # Review
    review_required: bool = False
    review_reasons: list[str] = Field(default_factory=list)

    # Error capture (non-fatal — envelope is written even if extraction partially fails)
    error: Optional[str] = None

    def flag_for_review(self, reason: str) -> None:
        self.review_required = True
        if reason not in self.review_reasons:
            self.review_reasons.append(reason)

    def has_substantive_content(self) -> bool:
        return bool(
            self.authority_grants
            or self.delegations
            or self.definitions
            or self.cross_references
            or self.prohibitions
        )
