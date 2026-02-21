"""Staging area — read/write ExtractionEnvelopes as JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from src.schemas.envelope import ExtractionEnvelope


class StagingArea:
    def __init__(self, staging_dir: str | Path):
        self.staging_dir = Path(staging_dir)
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self._review_path = self.staging_dir / "review_queue.jsonl"

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def write(self, envelope: ExtractionEnvelope) -> Path:
        """Write one envelope to a JSON file. Returns the file path."""
        # Sanitize identifier for use as filename
        safe_name = envelope.section_identifier.replace("/", "__").lstrip("_")
        fpath = self.staging_dir / f"{safe_name}.json"
        fpath.write_text(envelope.model_dump_json(indent=2))
        if envelope.review_required:
            self._append_review(envelope)
        return fpath

    def _append_review(self, envelope: ExtractionEnvelope) -> None:
        with open(self._review_path, "a") as f:
            f.write(
                json.dumps(
                    {
                        "section_identifier": envelope.section_identifier,
                        "reasons": envelope.review_reasons,
                    }
                )
                + "\n"
            )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def is_processed(self, section_identifier: str) -> bool:
        safe_name = section_identifier.replace("/", "__").lstrip("_")
        return (self.staging_dir / f"{safe_name}.json").exists()

    def read(self, section_identifier: str) -> ExtractionEnvelope | None:
        safe_name = section_identifier.replace("/", "__").lstrip("_")
        fpath = self.staging_dir / f"{safe_name}.json"
        if not fpath.exists():
            return None
        return ExtractionEnvelope.model_validate_json(fpath.read_text())

    def all_envelopes(self) -> list[ExtractionEnvelope]:
        results = []
        for fpath in sorted(self.staging_dir.glob("*.json")):
            try:
                results.append(ExtractionEnvelope.model_validate_json(fpath.read_text()))
            except Exception:
                pass
        return results

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def stats(self) -> dict:
        envelopes = self.all_envelopes()
        total = len(envelopes)
        with_grants = sum(1 for e in envelopes if e.authority_grants)
        needs_review = sum(1 for e in envelopes if e.review_required)
        errors = sum(1 for e in envelopes if e.error)
        by_domain: dict[str, int] = {}
        for e in envelopes:
            by_domain[e.domain] = by_domain.get(e.domain, 0) + 1
        return {
            "total_staged": total,
            "with_authority_grants": with_grants,
            "needs_review": needs_review,
            "errors": errors,
            "by_domain": by_domain,
        }
