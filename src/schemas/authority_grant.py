"""Schema 2: Authority Grant Extraction — the most critical schema."""

from typing import Optional

from pydantic import BaseModel, Field

from .base import CitationRef, ExtractionConfidence, ModalVerb, Threshold


class AuthorityGrantExtraction(BaseModel):
    """
    One AuthorityGrant node in the knowledge graph. A single subsection may
    yield multiple AuthorityGrantExtraction instances — one per distinct grant.

    Hard case rules:
    - 'Secretary concerned' → grantee = 'SECRETARY_CONCERNED' always
    - Implicit grantor (no named grantor) → grantor = 'CONGRESS'
    - Delegable not stated → delegable = None (statutory silence, do NOT default)
    """

    # --- Source ---
    section_identifier: str = Field(
        description="USLM identifier of the source subsection"
    )
    span_text: str = Field(
        description="Verbatim text of the specific grant clause being extracted"
    )

    # --- Grantor / Grantee ---
    grantor: str = Field(
        description=(
            "entity_id of who grants the authority. Use 'CONGRESS' for all USC sections "
            "where no explicit sub-grantor is named."
        )
    )
    grantee: str = Field(
        description=(
            "entity_id of who receives the authority. "
            "Use 'SECRETARY_CONCERNED' for unresolved 'Secretary concerned' references."
        )
    )

    # --- Authority content ---
    authority_text: str = Field(
        description="Plain-language description of what the grantee is authorized to do"
    )
    modal_verb: ModalVerb = Field(
        description="The operative modal verb. SHALL and MAY carry different legal obligations."
    )
    functions: list[str] = Field(
        description="function_ids from the controlled vocabulary this authority is exercised over"
    )

    # --- Scope and constraints ---
    conditions: list[str] = Field(
        default_factory=list,
        description=(
            "Conditions that must be satisfied before the authority can be exercised. "
            "Include verbatim cross-references (e.g. 'subject to section 4201'). "
            "Do NOT evaluate conditions — capture verbatim."
        )
    )
    thresholds: list[Threshold] = Field(
        default_factory=list,
        description="Monetary, temporal, or quantitative limits on the authority"
    )
    geographic_scope: Optional[str] = Field(
        default=None,
        description="Geographic limitation if stated (e.g. 'outside the United States')"
    )

    # --- Delegation ---
    delegable: Optional[bool] = Field(
        default=None,
        description=(
            "True=explicitly delegable, False=explicitly non-delegable, "
            "None=statutory silence. NEVER default to True or False — statutory silence is None."
        )
    )
    delegation_conditions: list[str] = Field(
        default_factory=list,
        description="Conditions on delegation if stated"
    )

    # --- Waiver ---
    waivable: bool = Field(
        default=False,
        description="True if the statute explicitly permits waiver of this authority/requirement"
    )
    waiver_authority: Optional[str] = Field(
        default=None,
        description="entity_id of who may grant a waiver, if stated"
    )

    # --- Cross-references ---
    cross_references: list[CitationRef] = Field(
        default_factory=list,
        description="All explicit cross-references within the grant clause"
    )
    contains_notwithstanding: bool = Field(
        default=False,
        description=(
            "True if this grant is prefaced with a notwithstanding clause. "
            "Also extract a CrossReferenceExtraction with reference_type=notwithstanding."
        )
    )

    # --- Metadata ---
    confidence: ExtractionConfidence
    notes: Optional[str] = Field(
        default=None,
        description="Ambiguities, hard cases, or reviewer guidance"
    )
