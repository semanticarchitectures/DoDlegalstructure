"""
Async LLM extraction pipeline using Claude.

Two-pass design per subsection:
  Pass 1 — SectionClassification (lightweight, ~200 tokens output)
  Pass 2 — Type-specific extractions based on classification results

Uses tool_use to enforce Pydantic schema output. Semaphore limits concurrency.
Skips already-staged sections so the pipeline is safely resumable.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Union

import anthropic

from src.parser.uslm_parser import ParsedSection, ParsedSubsection
from src.schemas.authority_grant import AuthorityGrantExtraction
from src.schemas.classification import SectionClassification, SectionType
from src.schemas.cross_reference import CrossReferenceExtraction, ReferenceType
from src.schemas.definition import DefinitionExtraction
from src.schemas.delegation import DelegationExtraction
from src.schemas.envelope import ExtractionEnvelope
from src.schemas.prohibition import ProhibitionExtraction

ParsedUnit = Union[ParsedSubsection, ParsedSection]

# ---------------------------------------------------------------------------
# System prompt components
# ---------------------------------------------------------------------------

_ENTITY_IDS = """
Known entity_ids (use exactly as written):
CONGRESS, PRESIDENT, SECDEF, DEPSECDEF, USD_A_S, USD_RD_E, USD_POLICY,
USD_COMPT, USD_INTEL, USD_PERSONNEL, SECARMY, SECNAV, SECAF, CJCS, VCJCS,
SECSTATE, SECRETARY_CONCERNED, DOD, DA, DON, DAF, OSD, CAPE, DAU,
CMC (Commandant of the Marine Corps), CSA (Chief of Staff Army),
CNO (Chief of Naval Operations), CSAF (Chief of Staff Air Force),
CSSPACEFORCE (Chief of Space Operations)
"""

_FUNCTION_IDS = """
Known function_ids (use the most specific applicable):
ORG.ESTABLISHMENT, ORG.AUTHORITY, ORG.REPORTING
ACQ.GEN, ACQ.GEN.AUTHORITY, ACQ.GEN.POLICY
ACQ.PLANNING, ACQ.PLANNING.STRATEGY, ACQ.PLANNING.REQUIREMENTS
ACQ.MDAP, ACQ.MDAP.MDA, ACQ.MDAP.ACAT, ACQ.MDAP.NUNN_MCCURDY, ACQ.MDAP.BASELINING
ACQ.CONTRACTS, ACQ.CONTRACTS.METHODS, ACQ.CONTRACTS.TYPES, ACQ.CONTRACTS.COMPETITION
ACQ.CONTRACTS.PRICING, ACQ.CONTRACTS.SOLE_SOURCE
ACQ.RDT_E, ACQ.RDT_E.BASIC, ACQ.RDT_E.APPLIED, ACQ.RDT_E.ADVANCED
ACQ.INDUSTRIAL, ACQ.INDUSTRIAL.BASE, ACQ.INDUSTRIAL.PRODUCTION, ACQ.INDUSTRIAL.DIBA
ACQ.PROP, ACQ.PROP.LOGISTICS, ACQ.PROP.DISPOSAL
ACQ.ARMY, ACQ.NAVY, ACQ.AF
OPS.COMMAND, OPS.COMMAND.CHAIN, OPS.COMMAND.COMBATANT
OPS.DEPLOYMENT, OPS.DEPLOYMENT.APPROVAL, OPS.DEPLOYMENT.AUTHORITIES
OPS.JOINT, OPS.JOINT.PLANNING, OPS.SECOPS
"""

_HARD_CASES = """
HARD CASE RULES (mandatory):
1. "Secretary concerned" → always grantee='SECRETARY_CONCERNED'. Never try to resolve.
2. "Notwithstanding section X..." → set contains_notwithstanding=true AND extract a
   CrossReferenceExtraction with reference_type='notwithstanding'.
3. No named grantor in a USC section → grantor='CONGRESS'. Always correct at USC level.
4. Delegable not stated → delegable=null/None. NEVER default to true or false.
5. Authority conditioned on another section → capture in conditions list with verbatim
   text. Do not evaluate the condition. Set contains_cross_reference=true.
6. Multi-section authority (condition in sibling subsection) → set confidence=MEDIUM or LOW.
"""

_CLASSIFY_SYSTEM = f"""You are a legal extraction specialist processing US Code Title 10 (Armed Forces).

Task: Classify the given statutory subsection and identify its semantic content.

{_ENTITY_IDS}
{_FUNCTION_IDS}
{_HARD_CASES}

Be conservative with confidence. If unclear, lower the confidence level.
Return JSON matching the SectionClassification schema exactly.
"""

_EXTRACT_SYSTEM = f"""You are a legal extraction specialist processing US Code Title 10 (Armed Forces).

Task: Extract structured legal data from the given statutory subsection.
The classification pass has already determined what schemas to apply.

{_ENTITY_IDS}
{_FUNCTION_IDS}
{_HARD_CASES}

Return a JSON object with keys matching what is asked. Be precise about modal verbs —
SHALL and MAY have different legal meanings and must never be collapsed.
"""


# ---------------------------------------------------------------------------
# Extractor
# ---------------------------------------------------------------------------

class LLMExtractor:
    def __init__(
        self,
        model: str = "claude-sonnet-4-6",
        max_concurrent: int = 5,
        staging=None,
    ):
        self._client = anthropic.AsyncAnthropic()
        self._model = model
        self._max_concurrent = max_concurrent
        self._semaphore: asyncio.Semaphore | None = None  # created inside event loop
        self._staging = staging  # StagingArea | None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def extract_all(
        self,
        sections: list[ParsedUnit],
        progress_callback=None,
    ) -> list[ExtractionEnvelope]:
        # Create semaphore here — inside the running event loop (fixes Python 3.9)
        self._semaphore = asyncio.Semaphore(self._max_concurrent)
        tasks = [self._extract_one(s, progress_callback) for s in sections]
        return await asyncio.gather(*tasks)

    async def extract_one(self, section: ParsedUnit) -> ExtractionEnvelope:
        # Create semaphore here for single-section calls
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self._max_concurrent)
        return await self._extract_one(section, None)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _extract_one(
        self, section: ParsedUnit, callback
    ) -> ExtractionEnvelope:
        identifier = section.identifier

        # Skip if already staged
        if self._staging and self._staging.is_processed(identifier):
            existing = self._staging.read(identifier)
            if existing:
                return existing

        envelope = self._build_envelope(section)

        async with self._semaphore:
            try:
                # Pass 1: classify
                classification = await self._classify(section)
                envelope.classification = classification

                # Pass 2: extract by type
                if SectionType.AUTHORITY_GRANT in classification.section_types:
                    grants = await self._extract_authority_grants(section)
                    envelope.authority_grants = grants

                if SectionType.DELEGATION in classification.section_types:
                    dels = await self._extract_delegations(section)
                    envelope.delegations = dels

                if SectionType.DEFINITION in classification.section_types:
                    defs = await self._extract_definitions(section)
                    envelope.definitions = defs

                if SectionType.PROHIBITION in classification.section_types:
                    prohbs = await self._extract_prohibitions(section)
                    envelope.prohibitions = prohbs

                # Always extract cross-references when flagged
                if (
                    classification.contains_cross_reference
                    or classification.contains_notwithstanding
                ):
                    refs = await self._extract_cross_references(section)
                    envelope.cross_references = refs

                # Flag for review based on confidence
                self._apply_review_flags(envelope)

            except Exception as e:
                envelope.error = str(e)
                envelope.flag_for_review(f"Extraction error: {type(e).__name__}")

        # Write to staging
        if self._staging:
            self._staging.write(envelope)

        if callback:
            callback(envelope)

        return envelope

    # ------------------------------------------------------------------
    # Classification pass
    # ------------------------------------------------------------------

    async def _classify(self, section: ParsedUnit) -> SectionClassification:
        schema = SectionClassification.model_json_schema()
        messages = [{"role": "user", "content": self._section_prompt(section)}]
        raw = await self._call_tool(
            system=_CLASSIFY_SYSTEM,
            messages=messages,
            tool_name="classify_section",
            tool_description="Classify a statutory subsection",
            input_schema=schema,
        )
        raw["section_identifier"] = section.identifier
        return SectionClassification.model_validate(raw)

    # ------------------------------------------------------------------
    # Type-specific extraction passes
    # ------------------------------------------------------------------

    async def _extract_authority_grants(
        self, section: ParsedUnit
    ) -> list[AuthorityGrantExtraction]:
        schema = {
            "type": "object",
            "properties": {
                "grants": {
                    "type": "array",
                    "items": AuthorityGrantExtraction.model_json_schema(),
                }
            },
            "required": ["grants"],
        }
        messages = [
            {
                "role": "user",
                "content": (
                    f"{self._section_prompt(section)}\n\n"
                    "Extract ALL authority grants. Return a 'grants' array — "
                    "one object per distinct grant of authority."
                ),
            }
        ]
        raw = await self._call_tool(
            system=_EXTRACT_SYSTEM,
            messages=messages,
            tool_name="extract_authority_grants",
            tool_description="Extract authority grants from a statutory subsection",
            input_schema=schema,
        )
        results = []
        for g in raw.get("grants", []):
            g["section_identifier"] = section.identifier
            try:
                results.append(AuthorityGrantExtraction.model_validate(g))
            except Exception:
                pass
        return results

    async def _extract_delegations(
        self, section: ParsedUnit
    ) -> list[DelegationExtraction]:
        schema = {
            "type": "object",
            "properties": {
                "delegations": {
                    "type": "array",
                    "items": DelegationExtraction.model_json_schema(),
                }
            },
            "required": ["delegations"],
        }
        messages = [
            {
                "role": "user",
                "content": (
                    f"{self._section_prompt(section)}\n\n"
                    "Extract ALL explicit statutory delegations of authority."
                ),
            }
        ]
        raw = await self._call_tool(
            system=_EXTRACT_SYSTEM,
            messages=messages,
            tool_name="extract_delegations",
            tool_description="Extract delegations from a statutory subsection",
            input_schema=schema,
        )
        results = []
        for d in raw.get("delegations", []):
            d["section_identifier"] = section.identifier
            try:
                results.append(DelegationExtraction.model_validate(d))
            except Exception:
                pass
        return results

    async def _extract_definitions(
        self, section: ParsedUnit
    ) -> list[DefinitionExtraction]:
        schema = {
            "type": "object",
            "properties": {
                "definitions": {
                    "type": "array",
                    "items": DefinitionExtraction.model_json_schema(),
                }
            },
            "required": ["definitions"],
        }
        messages = [
            {
                "role": "user",
                "content": (
                    f"{self._section_prompt(section)}\n\n"
                    "Extract ALL statutory definitions."
                ),
            }
        ]
        raw = await self._call_tool(
            system=_EXTRACT_SYSTEM,
            messages=messages,
            tool_name="extract_definitions",
            tool_description="Extract definitions from a statutory subsection",
            input_schema=schema,
        )
        results = []
        for d in raw.get("definitions", []):
            d["section_identifier"] = section.identifier
            try:
                results.append(DefinitionExtraction.model_validate(d))
            except Exception:
                pass
        return results

    async def _extract_prohibitions(
        self, section: ParsedUnit
    ) -> list[ProhibitionExtraction]:
        schema = {
            "type": "object",
            "properties": {
                "prohibitions": {
                    "type": "array",
                    "items": ProhibitionExtraction.model_json_schema(),
                }
            },
            "required": ["prohibitions"],
        }
        messages = [
            {
                "role": "user",
                "content": (
                    f"{self._section_prompt(section)}\n\n"
                    "Extract ALL prohibitions (shall not, may not, is prohibited)."
                ),
            }
        ]
        raw = await self._call_tool(
            system=_EXTRACT_SYSTEM,
            messages=messages,
            tool_name="extract_prohibitions",
            tool_description="Extract prohibitions from a statutory subsection",
            input_schema=schema,
        )
        results = []
        for p in raw.get("prohibitions", []):
            p["section_identifier"] = section.identifier
            try:
                results.append(ProhibitionExtraction.model_validate(p))
            except Exception:
                pass
        return results

    async def _extract_cross_references(
        self, section: ParsedUnit
    ) -> list[CrossReferenceExtraction]:
        schema = {
            "type": "object",
            "properties": {
                "cross_references": {
                    "type": "array",
                    "items": CrossReferenceExtraction.model_json_schema(),
                }
            },
            "required": ["cross_references"],
        }
        messages = [
            {
                "role": "user",
                "content": (
                    f"{self._section_prompt(section)}\n\n"
                    "Extract ALL cross-references to other sections, especially "
                    "notwithstanding clauses (reference_type='notwithstanding')."
                ),
            }
        ]
        raw = await self._call_tool(
            system=_EXTRACT_SYSTEM,
            messages=messages,
            tool_name="extract_cross_references",
            tool_description="Extract cross-references from a statutory subsection",
            input_schema=schema,
        )
        results = []
        for cr in raw.get("cross_references", []):
            cr["section_identifier"] = section.identifier
            try:
                results.append(CrossReferenceExtraction.model_validate(cr))
            except Exception:
                pass
        return results

    # ------------------------------------------------------------------
    # Core tool-use call
    # ------------------------------------------------------------------

    async def _call_tool(
        self,
        system: str,
        messages: list[dict],
        tool_name: str,
        tool_description: str,
        input_schema: dict,
        _retries: int = 6,
    ) -> dict:
        """
        Call the Claude API with exponential backoff on rate-limit (429) errors.
        The Anthropic SDK retries transient errors twice by default; this adds
        a broader retry loop so the pipeline can sustain a long run without
        human intervention even on a low-quota account.
        """
        import random

        for attempt in range(_retries):
            try:
                response = await self._client.messages.create(
                    model=self._model,
                    max_tokens=4096,
                    system=system,
                    tools=[
                        {
                            "name": tool_name,
                            "description": tool_description,
                            "input_schema": input_schema,
                        }
                    ],
                    tool_choice={"type": "tool", "name": tool_name},
                    messages=messages,
                )
                for block in response.content:
                    if block.type == "tool_use":
                        return block.input
                raise ValueError(f"No tool_use block in response for {tool_name}")

            except anthropic.RateLimitError as e:
                if attempt == _retries - 1:
                    raise
                # Respect retry-after header if present, otherwise back off
                retry_after = float(
                    getattr(e, "response", None) and
                    e.response.headers.get("retry-after", 0) or 0
                )
                wait = max(retry_after, 2 ** attempt) + random.uniform(0, 1)
                await asyncio.sleep(wait)

            except anthropic.APIStatusError as e:
                # Retry on 5xx server errors; surface everything else immediately
                if e.status_code >= 500 and attempt < _retries - 1:
                    wait = 2 ** attempt + random.uniform(0, 1)
                    await asyncio.sleep(wait)
                else:
                    raise

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _section_prompt(self, section: ParsedUnit) -> str:
        heading = ""
        if isinstance(section, ParsedSubsection):
            heading = (
                f"Section: {section.section_num} {section.section_heading or ''}\n"
                f"Subsection: {section.label} {section.heading or ''}\n"
                f"Chapter: {section.chapter_heading or ''}\n"
                f"Part: {section.part_heading or ''}\n"
            )
        else:
            heading = (
                f"Section: {section.section_num} {section.heading or ''}\n"
                f"Chapter: {section.chapter_heading or ''}\n"
                f"Part: {section.part_heading or ''}\n"
            )
        return (
            f"USLM Identifier: {section.identifier}\n"
            f"{heading}\n"
            f"STATUTORY TEXT:\n{section.full_text}"
        )

    def _build_envelope(self, section: ParsedUnit) -> ExtractionEnvelope:
        common = dict(
            section_identifier=section.identifier,
            section_num=getattr(section, "section_num", ""),
            domain=section.domain,
            priority=section.priority,
            full_text=section.full_text,
            model_used=self._model,
            chapter_heading=getattr(section, "chapter_heading", None),
            subpart_heading=getattr(section, "subpart_heading", None),
            part_heading=getattr(section, "part_heading", None),
            subtitle_heading=getattr(section, "subtitle_heading", None),
        )
        if isinstance(section, ParsedSubsection):
            common["section_heading"] = section.section_heading
        else:
            common["section_heading"] = section.heading
        return ExtractionEnvelope(**common)

    def _apply_review_flags(self, envelope: ExtractionEnvelope) -> None:
        from src.schemas.base import ExtractionConfidence

        for grant in envelope.authority_grants:
            if grant.confidence == ExtractionConfidence.LOW:
                envelope.flag_for_review(
                    f"LOW confidence authority grant in {envelope.section_identifier}"
                )
            if grant.delegable is None:
                envelope.flag_for_review(
                    "Delegability is null (statutory silence) — verify"
                )
        for d in envelope.delegations:
            if d.confidence == ExtractionConfidence.LOW:
                envelope.flag_for_review(
                    f"LOW confidence delegation in {envelope.section_identifier}"
                )
