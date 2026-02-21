"""Schema 7: Prohibition Extraction."""

from typing import Optional

from pydantic import BaseModel, Field

from .base import CitationRef, ExtractionConfidence


class ProhibitionExtraction(BaseModel):
    section_identifier: str = Field(
        description="USLM identifier of the source subsection"
    )
    prohibited_entity: str = Field(
        description="entity_id of who is prohibited from acting"
    )
    prohibited_action: str = Field(
        description="Plain-language description of the prohibited action"
    )
    functions: list[str] = Field(
        description="function_ids the prohibition is scoped to"
    )
    exceptions: list[str] = Field(
        default_factory=list,
        description="Statutory exceptions to the prohibition"
    )
    cross_references: list[CitationRef] = Field(
        default_factory=list,
    )
    statutory_text: str = Field(
        description="Verbatim prohibition clause"
    )
    confidence: ExtractionConfidence
    notes: Optional[str] = None
