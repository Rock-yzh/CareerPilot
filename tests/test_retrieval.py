"""Member 2 · Evidence retrieval sufficiency and retry tests."""

from careerpilot.agents.retrieval import EvidenceRetriever
from careerpilot.schemas import CandidateEvidence, JobRequirement


def evidence(key, value, evidence_id="ev-1", *, confirmed=True):
    return CandidateEvidence(
        evidence_id=evidence_id,
        source_id="profile-1",
        text=f"Candidate fact for {key}.",
        provenance="Synthetic test fixture",
        confirmed=confirmed,
        sensitive=False,
        fact_key=key,
        boolean_value=value if type(value) is bool else None,
        fact_value=None if type(value) is bool else value,
    )


def requirement(key="skill.python"):
    return JobRequirement(fact_key=key, label="Python skill")


def test_seed_evidence_satisfies_requirement_without_retry():
    report = EvidenceRetriever(max_retries=2).retrieve(
        [requirement()], [evidence("skill.python", True)],
    )
    assert report.sufficient_fact_keys == ["skill.python"]
    assert report.unresolved_fact_keys == []
    assert report.attempts_by_fact_key == {"skill.python": 0}


def test_missing_evidence_triggers_bounded_retry_and_can_be_resolved():
    calls = []

    def search(key):
        calls.append(key)
        return [evidence(key, True, "retrieved-1")]

    report = EvidenceRetriever(search, max_retries=2).retrieve([requirement()], [])
    assert calls == ["skill.python"]
    assert report.sufficient_fact_keys == ["skill.python"]
    assert report.attempts_by_fact_key == {"skill.python": 1}
    assert [item.evidence_id for item in report.evidence] == ["retrieved-1"]


def test_unconfirmed_retrieval_remains_unknown_after_retry_budget():
    calls = []

    def search(key):
        calls.append(key)
        return [evidence(key, True, "unconfirmed", confirmed=False)]

    report = EvidenceRetriever(search, max_retries=2).retrieve([requirement()], [])
    assert calls == ["skill.python", "skill.python"]
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.attempts_by_fact_key == {"skill.python": 2}


def test_explicit_negative_fact_is_not_retried_as_a_retrieval_gap():
    calls = []
    report = EvidenceRetriever(lambda key: calls.append(key) or [], max_retries=3).retrieve(
        [requirement()], [evidence("skill.python", False)],
    )
    assert calls == []
    assert report.unresolved_fact_keys == []
    assert report.sufficient_fact_keys == []


def test_retrieval_error_is_recorded_and_gap_is_preserved():
    def search(key):
        raise OSError("private source detail must not enter the report")

    report = EvidenceRetriever(search, max_retries=2).retrieve([requirement()], [])
    assert report.unresolved_fact_keys == ["skill.python"]
    assert report.errors_by_fact_key == {"skill.python": "retrieval_source_error"}
    assert "private source detail" not in str(report.__dict__)


def test_duplicate_requirement_keys_are_retrieved_once():
    report = EvidenceRetriever().retrieve(
        [requirement(), requirement()], [evidence("skill.python", True)],
    )
    assert report.attempts_by_fact_key == {"skill.python": 0}


def test_retry_count_is_bounded():
    import pytest

    with pytest.raises(ValueError, match="max_retries"):
        EvidenceRetriever(max_retries=4)
