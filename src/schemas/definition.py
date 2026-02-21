"""Schema 5: Definition Extraction.

Critical for entity resolution — many entities are defined in §101 or in
chapter-level definition sections before appearing in authority grants.
"""

from typing import Optional

from pydantic import BaseModel, Field

from .base import ExtractionConfidence


class DefinitionScope(str):
    TITLE = "title"       # applies everywhere in Title 10
    CHAPTER = "chapter"   # applies only within this chapter
    SECTION = "section"   # applies only within this section


class DefinitionExtraction(BaseModel):
    section_identifier: str = Field(
        description="USLM identifier of the source subsection"
    )
    term: str = Field(
        description="The term being defined, as it appears in the statute"
    )
    definition_text: str = Field(
        description="The statutory definition text"
    )
    scope: str = Field(
        description=(
            "Where the definition applies: 'title', 'chapter', or 'section'. "
            "Check for language like 'in this title', 'in this chapter', 'in this section'."
        )
    )
    entity_id_if_entity: Optional[str] = Field(
        default=None,
        description=(
            "If this definition defines an entity (office, position, body), "
            "the entity_id from the controlled vocabulary, or a proposed new entity_id."
        )
    )
    is_novel_entity: bool = Field(
        default=False,
        description="True if entity_id_if_entity is not in the pre-seeded entity list"
    )
    confidence: ExtractionConfidence
    notes: Optional[str] = None
