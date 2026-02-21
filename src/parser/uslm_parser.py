"""
USLM XML parser for US Code Title 10.

Extracts subsections as the atomic processing unit. Each ParsedSubsection
carries full hierarchy context (subtitle → part → subpart → chapter → section)
and a domain/priority assignment used by the extraction pipeline.

Domain/priority rules are based on part identifiers, which are stable and
unambiguous (unlike heading keyword matching):

  Priority 1 (ACQ):  stA/ptV (all subparts), stB/ptIV, stC/ptIV, stD/ptIV
  Priority 2 (OPS):  stA/ptI, stA/ptVI
  Priority 3 (ORG):  stA/ptIV, stE/ptV, stE/ptI, stB/ptI, stC/ptI, stD/ptI
  Priority 0 (PERS): any ptII, any ptIII, any ptIV in stC (general admin), stF
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

NS = "http://xml.house.gov/schemas/uslm/1.0"


def _T(local: str) -> str:
    return f"{{{NS}}}{local}"


# ---------------------------------------------------------------------------
# Domain classification by part identifier prefix
# ---------------------------------------------------------------------------

# (prefix, domain, priority)
_DOMAIN_RULES: list[tuple[str, str, int]] = [
    # Acquisition — highest priority
    ("/us/usc/t10/stA/ptV",   "ACQ",  1),  # Subtitle A Part V (all subparts)
    ("/us/usc/t10/stB/ptIV",  "ACQ",  1),  # Army procurement
    ("/us/usc/t10/stC/ptIV",  "ACQ",  1),  # Navy general admin / procurement
    ("/us/usc/t10/stD/ptIV",  "ACQ",  1),  # Air Force procurement
    ("/us/usc/t10/stE/ptV",   "ACQ",  1),  # Reserve procurement
    # Operations / Organization — second priority
    ("/us/usc/t10/stA/ptI",   "OPS",  2),  # Organization & General Military Powers
    ("/us/usc/t10/stA/ptVI",  "OPS",  2),  # Elements of DoD
    ("/us/usc/t10/stB/ptI",   "ORG",  3),
    ("/us/usc/t10/stC/ptI",   "ORG",  3),
    ("/us/usc/t10/stD/ptI",   "ORG",  3),
    ("/us/usc/t10/stE/ptI",   "ORG",  3),
    # Service supply/property — lower but not excluded
    ("/us/usc/t10/stA/ptIV",  "ORG",  3),
    # Personnel / Training / Education — excluded
    ("/us/usc/t10/stA/ptII",  "PERS", 0),
    ("/us/usc/t10/stA/ptIII", "PERS", 0),
    ("/us/usc/t10/stB/ptII",  "PERS", 0),
    ("/us/usc/t10/stB/ptIII", "PERS", 0),
    ("/us/usc/t10/stC/ptII",  "PERS", 0),
    ("/us/usc/t10/stC/ptIII", "PERS", 0),
    ("/us/usc/t10/stD/ptII",  "PERS", 0),
    ("/us/usc/t10/stD/ptIII", "PERS", 0),
    ("/us/usc/t10/stE/ptII",  "PERS", 0),
    ("/us/usc/t10/stE/ptIII", "PERS", 0),
    ("/us/usc/t10/stE/ptIV",  "PERS", 0),
    ("/us/usc/t10/stF",       "PERS", 0),
]


def _classify_part(part_identifier: Optional[str]) -> tuple[str, int]:
    """Return (domain, priority) for a part identifier."""
    if not part_identifier:
        return "OTHER", 3
    for prefix, domain, priority in _DOMAIN_RULES:
        if part_identifier.startswith(prefix):
            return domain, priority
    return "OTHER", 3


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class ParsedSubsection:
    # Own identity
    identifier: str           # /us/usc/t10/s113/a
    label: str                # "(a)"
    heading: Optional[str]    # "In General." (often None)
    full_text: str            # complete text of this subsection

    # Parent section
    section_identifier: str   # /us/usc/t10/s113
    section_num: str          # "§ 113."
    section_heading: Optional[str]

    # Hierarchy (may be None for sections outside the part/subpart structure)
    subtitle_identifier: Optional[str] = None
    subtitle_heading: Optional[str] = None
    part_identifier: Optional[str] = None
    part_heading: Optional[str] = None
    subpart_identifier: Optional[str] = None
    subpart_heading: Optional[str] = None
    chapter_identifier: Optional[str] = None
    chapter_heading: Optional[str] = None

    # Domain classification
    domain: str = "OTHER"
    priority: int = 3         # 0=excluded, 1=ACQ, 2=OPS, 3=ORG/OTHER


@dataclass
class ParsedSection:
    """A section with no explicit subsections — treated as its own unit."""
    identifier: str
    section_num: str
    heading: Optional[str]
    full_text: str

    subtitle_identifier: Optional[str] = None
    subtitle_heading: Optional[str] = None
    part_identifier: Optional[str] = None
    part_heading: Optional[str] = None
    subpart_identifier: Optional[str] = None
    subpart_heading: Optional[str] = None
    chapter_identifier: Optional[str] = None
    chapter_heading: Optional[str] = None

    domain: str = "OTHER"
    priority: int = 3


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class USLMParser:
    def __init__(self, xml_path: str):
        self._tree = ET.parse(xml_path)
        self._root = self._tree.getroot()
        # Build child→parent map for ancestor traversal
        self._parent: dict[ET.Element, ET.Element] = {
            child: parent
            for parent in self._root.iter()
            for child in parent
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def parse(
        self,
        min_priority: int = 1,
        max_priority: int = 3,
    ) -> list[ParsedSubsection | ParsedSection]:
        """
        Parse all sections/subsections and return those whose domain priority
        falls within [min_priority, max_priority].

        Priority 0 (PERS) is always excluded regardless of range.
        """
        results: list[ParsedSubsection | ParsedSection] = []

        for sec_elem in self._root.iter(_T("section")):
            identifier = sec_elem.get("identifier", "")
            if not identifier or not identifier.startswith("/us/usc/t10/s"):
                # Skip non-canonical sections (e.g., embedded quoted content)
                continue

            ctx = self._build_context(sec_elem)
            domain, priority = _classify_part(ctx.get("part_identifier"))

            if priority == 0 or priority < min_priority or priority > max_priority:
                continue

            subsections = sec_elem.findall(_T("subsection"))
            if subsections:
                for sub in subsections:
                    ps = self._parse_subsection(sub, sec_elem, ctx, domain, priority)
                    results.append(ps)
            else:
                # Treat the whole section as the unit
                ps = self._parse_section_as_unit(sec_elem, ctx, domain, priority)
                if ps:
                    results.append(ps)

        return results

    def stats(self) -> dict:
        """Return counts by domain/priority without filtering."""
        counts: dict[str, int] = {}
        for sec_elem in self._root.iter(_T("section")):
            identifier = sec_elem.get("identifier", "")
            if not identifier or not identifier.startswith("/us/usc/t10/s"):
                continue
            ctx = self._build_context(sec_elem)
            domain, priority = _classify_part(ctx.get("part_identifier"))
            key = f"{domain}(priority={priority})"
            n_subs = len(sec_elem.findall(_T("subsection")))
            counts[key] = counts.get(key, 0) + max(n_subs, 1)
        return counts

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_context(self, elem: ET.Element) -> dict:
        """Walk ancestors to collect subtitle/part/subpart/chapter context."""
        ctx: dict = {}
        ancestor = elem
        while ancestor in self._parent:
            ancestor = self._parent[ancestor]
            tag = ancestor.tag.split("}")[1] if "}" in ancestor.tag else ancestor.tag
            ident = ancestor.get("identifier")
            heading = self._get_heading(ancestor)
            if tag == "subtitle" and "subtitle_identifier" not in ctx:
                ctx["subtitle_identifier"] = ident
                ctx["subtitle_heading"] = heading
            elif tag == "part" and "part_identifier" not in ctx:
                ctx["part_identifier"] = ident
                ctx["part_heading"] = heading
            elif tag == "subpart" and "subpart_identifier" not in ctx:
                ctx["subpart_identifier"] = ident
                ctx["subpart_heading"] = heading
            elif tag == "chapter" and "chapter_identifier" not in ctx:
                ctx["chapter_identifier"] = ident
                ctx["chapter_heading"] = heading
        return ctx

    def _parse_subsection(
        self,
        sub: ET.Element,
        sec_elem: ET.Element,
        ctx: dict,
        domain: str,
        priority: int,
    ) -> ParsedSubsection:
        identifier = sub.get("identifier", "")
        label = self._get_num(sub) or ""
        heading = self._get_heading(sub)
        full_text = self._get_full_text(sub)

        sec_identifier = sec_elem.get("identifier", "")
        sec_num = self._get_num(sec_elem) or ""
        sec_heading = self._get_heading(sec_elem)

        return ParsedSubsection(
            identifier=identifier,
            label=label,
            heading=heading,
            full_text=full_text,
            section_identifier=sec_identifier,
            section_num=sec_num,
            section_heading=sec_heading,
            domain=domain,
            priority=priority,
            **ctx,
        )

    def _parse_section_as_unit(
        self,
        sec_elem: ET.Element,
        ctx: dict,
        domain: str,
        priority: int,
    ) -> Optional[ParsedSection]:
        full_text = self._get_full_text(sec_elem)
        if not full_text.strip():
            return None
        return ParsedSection(
            identifier=sec_elem.get("identifier", ""),
            section_num=self._get_num(sec_elem) or "",
            heading=self._get_heading(sec_elem),
            full_text=full_text,
            domain=domain,
            priority=priority,
            **ctx,
        )

    @staticmethod
    def _get_heading(elem: ET.Element) -> Optional[str]:
        h = elem.find(_T("heading"))
        if h is None:
            return None
        text = "".join(h.itertext()).strip()
        return text or None

    @staticmethod
    def _get_num(elem: ET.Element) -> Optional[str]:
        n = elem.find(_T("num"))
        if n is None:
            return None
        text = "".join(n.itertext()).strip()
        return text or None

    @staticmethod
    def _get_full_text(elem: ET.Element) -> str:
        return " ".join("".join(elem.itertext()).split())
