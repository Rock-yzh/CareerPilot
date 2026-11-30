"""Member 2 · Evidence retrieval with explicit sufficiency and bounded retries.

This module provides a deterministic keyed retriever for the current local
evidence set and an injectable search function for future approved RAG stores.
It never turns text similarity into a confirmed fact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Callable, Iterable

from pydantic import TypeAdapter

from ..matching import evaluate_requirement
from ..schemas import CandidateEvidence, JobRequirement


EvidenceSearch = Callable[[str], Iterable[CandidateEvidence]]


class JsonEvidenceStore:
    """Small local retrieval index over explicitly approved candidate JSON files.

    Each file must contain an 'evidence' array using the shared CandidateEvidence
    schema. Retrieval is exact by normalized fact_key; it never assigns facts from
    prose or silently confirms an unverified record. Unavailable sources are
    reported at query time so the agent can preserve an unknown result gracefully.
    """

    def __init__(self, paths: Iterable[str | Path]) -> None:
        self._records: list[CandidateEvidence] = []
        self._errors: list[str] = []
        seen: dict[str, CandidateEvidence] = {}
        conflicts: set[str] = set()
        for source_path in paths:
            path = Path(source_path)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                rows = payload.get("evidence") if isinstance(payload, dict) else None
                if not isinstance(rows, list):
                    raise ValueError("invalid_evidence_file")
                records = TypeAdapter(list[CandidateEvidence]).validate_python(rows)
            except Exception:
                # Do not include file paths, contents or exception text in logs.
                self._errors.append("candidate_evidence_source_invalid")
                continue
            for record in records:
                previous = seen.get(record.evidence_id)
                if previous is not None and previous != record:
                    conflicts.add(record.evidence_id)
                    self._errors.append("duplicate_evidence_id_conflict")
                    continue
                if previous is None:
                    seen[record.evidence_id] = record
                    self._records.append(record.model_copy(deep=True))
        self._records = [
            record for record in self._records if record.evidence_id not in conflicts
        ]

    def search(self, fact_key: str) -> list[CandidateEvidence]:
        """Return exact fact-key matches or report unavailable source data."""
        found = [
            record.model_copy(deep=True)
            for record in self._records
            if record.fact_key == fact_key
        ]
        if not found and self._errors:
            raise RuntimeError("candidate_evidence_source_unavailable")
        return found


@dataclass
class RetrievalReport:
    """Auditable retrieval outcome; contains IDs and fact keys, not source text."""

    evidence: list[CandidateEvidence] = field(default_factory=list)
    sufficient_fact_keys: list[str] = field(default_factory=list)
    unresolved_fact_keys: list[str] = field(default_factory=list)
    attempts_by_fact_key: dict[str, int] = field(default_factory=dict)
    errors_by_fact_key: dict[str, str] = field(default_factory=dict)


class EvidenceRetriever:
    """Retrieve evidence by exact fact key, then optionally retry an approved RAG source."""

    def __init__(
        self,
        search_fn: EvidenceSearch | None = None,
        *,
        max_retries: int = 1,
    ) -> None:
        if max_retries < 0 or max_retries > 3:
            raise ValueError("max_retries must be between 0 and 3")
        self.search_fn = search_fn
        self.max_retries = max_retries

    @staticmethod
    def _unique(records: Iterable[CandidateEvidence]) -> list[CandidateEvidence]:
        found: dict[str, CandidateEvidence] = {}
        for record in records:
            previous = found.get(record.evidence_id)
            if previous is not None and previous != record:
                raise ValueError("duplicate_evidence_id_conflict")
            found.setdefault(record.evidence_id, record)
        return list(found.values())

    def retrieve(
        self,
        requirements: list[JobRequirement],
        seed_evidence: list[CandidateEvidence],
    ) -> RetrievalReport:
        """Check sufficiency for each requirement and retry only unresolved keys."""
        evidence = self._unique(seed_evidence)
        report = RetrievalReport(evidence=evidence)
        unique_requirements: dict[str, JobRequirement] = {}
        for requirement in requirements:
            unique_requirements.setdefault(requirement.fact_key, requirement)

        for fact_key, requirement in unique_requirements.items():
            outcome, _ = evaluate_requirement(requirement, evidence)
            attempts = 0

            while outcome == "unknown" and self.search_fn is not None and attempts < self.max_retries:
                attempts += 1
                try:
                    retrieved = list(self.search_fn(fact_key))
                    evidence = self._unique([*evidence, *retrieved])
                except Exception:
                    report.errors_by_fact_key[fact_key] = "retrieval_source_error"
                    break
                outcome, _ = evaluate_requirement(requirement, evidence)

            report.attempts_by_fact_key[fact_key] = attempts
            if outcome == "eligible":
                report.sufficient_fact_keys.append(fact_key)
            else:
                # An explicit mismatch is not a retrieval gap; it is a match failure.
                if outcome == "unknown":
                    report.unresolved_fact_keys.append(fact_key)

        report.evidence = evidence
        return report
