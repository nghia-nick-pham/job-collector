from typing import Any

import pytest

from jobcollector.sources.xray_config import XrayQuery, load_query

EXAMPLE_URL = (
    "https://www.google.com/search?q=(site:myworkdayjobs.com+OR+site:jobs.smartrecruiters.com)"
    "+(%22Software+Engineer%22+OR+%22Data+Engineer%22)"
    "+(%22Java%22+OR+%22Spring+Boot%22+OR+%22Angular%22+OR+%22AWS%22+OR+%22PYTHON%22)"
    "+(%22Toronto%22+OR+%22Vaughan%22+OR+%22Ontario%22+OR+%22Canada%22)&tbs=qdr:w"
)
EXAMPLE_Q = (
    '(site:myworkdayjobs.com OR site:jobs.smartrecruiters.com) ("Software Engineer" OR'
    ' "Data Engineer") ("Java" OR "Spring Boot" OR "Angular" OR "AWS" OR "PYTHON")'
    ' ("Toronto" OR "Vaughan" OR "Ontario" OR "Canada")'
)


def load(**xray: Any) -> XrayQuery | None:
    return load_query({"xray": xray})


def test_missing_section_turns_source_off() -> None:
    assert load_query({}) is None


def test_raw_query_passes_through_with_defaults() -> None:
    assert load(query=f"  {EXAMPLE_Q} ") == XrayQuery(EXAMPLE_Q, "qdr:w", 20)


def test_pasted_url_is_decoded() -> None:
    assert load(query=EXAMPLE_URL, recency="qdr:m") == XrayQuery(EXAMPLE_Q, "qdr:w", 20)


def test_url_without_tbs_uses_recency() -> None:
    query = load(query="https://www.google.ca/search?q=site%3Ajobs.lever.co+%22Data%22", recency="qdr:d")
    assert query == XrayQuery('site:jobs.lever.co "Data"', "qdr:d", 20)


def test_empty_recency_means_any_time() -> None:
    assert load(query="x", recency=None, results=5) == XrayQuery("x", "", 5)


@pytest.mark.parametrize(
    "xray",
    [
        "not a mapping",
        {},
        {"query": "  "},
        {"query": ["a", "b"]},
        {"query": "x", "results": 0},
        {"query": "x", "results": 101},
        {"query": "x", "results": True},
        {"query": "x", "results": "20"},
        {"query": "x", "recency": 7},
        {"query": "https://www.bing.com/search?q=x"},
        {"query": "https://www.google.com/maps?q=x"},
        {"query": "https://www.google.com/search?tbs=qdr:w"},
        {"query": "https://notgoogle.com/search?q=x"},
    ],
)
def test_bad_values_are_rejected(xray: Any) -> None:
    with pytest.raises(ValueError, match="config.yaml: xray"):
        load_query({"xray": xray})
