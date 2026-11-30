# Member 2 handoff · discovery and matching

**Branch:** `feature/member2-discovery`

## Implemented

| File | Responsibility |
| --- | --- |
| `careerpilot/tools/job_search.py` | Read-only Greenhouse public-board search, HTML cleanup, normalized `JobRecord` output, offline fixture replay, per-board error isolation |
| `careerpilot/agents/retrieval.py` | Exact fact-key retrieval, evidence sufficiency checks, bounded retries through an injectable approved source, unresolved-gap reporting |
| `careerpilot/agents/discovery.py` | Implements the shared `DiscoveryAgent` protocol by combining ATS discovery, the evidence retriever and the existing three-state matcher |
| `careerpilot/prompts/discovery.md` | Prompt guidance for untrusted job descriptions, confirmed evidence, three-state eligibility and human clarification |
| `tests/test_job_search.py` | Greenhouse normalization, replay, malformed rows, timeout, partial failure and deduplication |
| `tests/test_retrieval.py` | Sufficiency, retry limits, explicit negative facts and retrieval errors |
| `tests/test_discovery.py` | Discovery and matching protocol integration |

## Public API

```python
from careerpilot.agents import Discovery, EvidenceRetriever
from careerpilot.config import RuntimeConfig

discovery = Discovery(
    {"Example Company": "example-board-token"},
    mode="replay",
    fixture_path="data/fixtures/greenhouse.json",
    retriever=EvidenceRetriever(search_fn=None, max_retries=1),
)
```

For a live public Greenhouse board, set `mode="live"`. No API key or candidate login is used. The default HTTP client is read-only and has a timeout. Tests can inject an `http_get(url, timeout)` function.

Replay fixture shape:

```json
{
  "boards": {
    "example-board-token": {
      "jobs": [
        {
          "id": 123,
          "title": "Software Engineering Intern",
          "absolute_url": "https://boards.greenhouse.io/example/jobs/123",
          "location": {"name": "Singapore"},
          "content": "<p>Public job description</p>"
        }
      ]
    }
  }
}
```

## Safety and integration notes

- Company display names are supplied by the caller; they are never guessed from a board token.
- A free-form JD is not a verified requirement list. New ATS records have empty requirements and `requirements_complete=False`, so a positive eligibility result is not claimed from an unstructured listing.
- A missing or failed board is reported in `Discovery.last_search_issues`; successful results from other boards remain available.
- Evidence retrieval joins by exact `fact_key`. Similar wording alone never establishes a qualification.
- Retrieval retries are bounded (0–3). An unresolved fact remains `unknown` and is available in `Discovery.last_retrieval_report` for orchestrator clarification.
- The existing deterministic matcher remains the sole owner of eligibility decisions, preserving its `eligible / ineligible / unknown` contract.
- The injected evidence search function is the integration point for an approved vector or document RAG store. No private candidate source is accessed implicitly.

## Verification status

The tests have been added but could not be executed in this environment because outbound GitHub access is unavailable. Run the focused tests and then the full suite from the repository root:

```bash
python -m pytest -q tests/test_job_search.py tests/test_retrieval.py tests/test_discovery.py
python -m pytest -q
```
