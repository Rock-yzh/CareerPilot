"""Member 2 · Evidence retrieval with explicit sufficiency and bounded retries.

This module provides a deterministic keyed retriever for the current local
evidence set and an injectable search function for future approved RAG stores.
It never turns text similarity into a confirmed fact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable

from ..matching import evaluate_requirement
from ..schemas import CandidateEvidence, JobRequirement


EvidenceSearch = Callable[[str], Iterable[CandidateEvidence]]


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
