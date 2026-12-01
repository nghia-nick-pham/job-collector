import io
import json
import logging
from datetime import date
from typing import Any
from urllib.error import HTTPError, URLError

import pytest

from jobcollector.models import Job
from jobcollector.sources import xray
from jobcollector.sources.xray_config import XrayQuery

KEY = "the-key"
QUERY = XrayQuery('site:jobs.lever.co "Data Engineer"', "qdr:w", 20)
LEVER = "https://jobs.lever.co/acme-corp/0a1b2c3d-4e5f-6789-abcd-ef0123456789"
HITS = [
    {"title": "Acme Corp - Senior Data Engineer", "link": LEVER, "snippet": "Build  &amp; run"},
    {"title": "Acme Corp - Senior Data Engineer", "link": LEVER + "/apply", "snippet": "dup"},
    {
        "title": "Job Application for Software Engineer, Platform at Shopify",
        "link": "https://job-boards.greenhouse.io/shopify/jobs/123",
    },
    {
        "title": "Data Engineer - Clever Pipelines | BoschGroup | SmartRecruiters",
        "link": "https://jobs.smartrecruiters.com/BoschGroup/744000012345678-data-engineer",
    },
    {"title": "Careers at Acme", "link": "https://jobs.lever.co/acme-corp"},
    {"title": "Data Engineer jobs", "link": "https://ca.indeed.com/q-data-engineer-jobs.html"},
    "junk",
]
NO_RESULTS = {"error": "Google hasn't returned any results for this query."}


def postings(count: int, offset: int = 0) -> dict[str, Any]:
    links = [f"{LEVER[:-2]}{offset + i:02}" for i in range(count)]
    return {"organic_results": [{"link": link, "title": "Dev"} for link in links]}


def run(
    monkeypatch: pytest.MonkeyPatch, reply: Any, query: XrayQuery = QUERY
) -> tuple[list[Job], int, list[dict[str, str]]]:
    calls: list[dict[str, str]] = []

    def fake(params: dict[str, str]) -> Any:
        assert params.pop("api_key") == KEY
        calls.append(params)
        return reply(params) if callable(reply) else reply

    monkeypatch.setattr(xray, "_get_json", fake)
    jobs, skipped = xray.collect(KEY, query)
    return jobs, skipped, calls


def http_error(code: int, body: Any) -> HTTPError:
    data = io.BytesIO(json.dumps(body).encode())
    url = f"{xray._SEARCH_URL}?api_key={KEY}"
    return HTTPError(url, code, "error", {}, data)  # type: ignore[arg-type]


def test_top_20_is_two_pages_of_10_without_autocorrect(monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, calls = run(monkeypatch, lambda p: postings(10, int(p["start"])))
    base = {
        "engine": "google",
        "q": QUERY.q,
        "google_domain": "google.ca",
        "gl": "ca",
        "nfpr": "1",
        "num": "10",
        "tbs": "qdr:w",
    }
    assert calls == [{**base, "start": "0"}, {**base, "start": "10"}]


def test_no_tbs_when_any_time(monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, calls = run(monkeypatch, NO_RESULTS, XrayQuery("q", "", 20))
    assert "tbs" not in calls[0]


def test_short_page_stops_paging(monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, calls = run(monkeypatch, {"organic_results": HITS[:3]})
    assert len(calls) == 1


def test_no_results_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def reply(params: dict[str, str]) -> Any:
        return postings(10) if params["start"] == "0" else NO_RESULTS

    jobs, skipped, calls = run(monkeypatch, reply)
    assert (len(jobs), skipped, len(calls)) == (10, 0, 2)


def test_results_not_a_multiple_of_10_are_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs, _, _ = run(monkeypatch, lambda p: postings(10, int(p["start"])), XrayQuery("q", "", 15))
    assert len(jobs) == 15


def test_parses_ats_hits_and_counts_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs, skipped, _ = run(monkeypatch, {"organic_results": HITS})
    assert jobs == [
        Job(
            "xray",
            "Senior Data Engineer",
            "Acme Corp",
            "",
            LEVER,
            "lever:acme-corp:0a1b2c3d-4e5f-6789-abcd-ef0123456789",
            "Build & run",
        ),
        Job(
            "xray",
            "Software Engineer, Platform",
            "Shopify",
            "",
            "https://job-boards.greenhouse.io/shopify/jobs/123",
            "greenhouse:shopify:123",
            "",
        ),
        Job(
            "xray",
            "Data Engineer - Clever Pipelines",
            "BoschGroup",
            "",
            "https://jobs.smartrecruiters.com/BoschGroup/744000012345678-data-engineer",
            "smartrecruiters:boschgroup:744000012345678",
            "",
        ),
    ]
    assert skipped == 3  # listing page, non-ATS site, malformed hit


def test_site_name_is_removed_from_title(monkeypatch: pytest.MonkeyPatch) -> None:
    hit = {"title": "Jr. Software Engineer - Myworkdayjobs.com", "link": LEVER}
    jobs, _, _ = run(monkeypatch, {"organic_results": [hit]})
    assert jobs[0].title == "Jr. Software Engineer"


def test_hit_without_title_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs, skipped, _ = run(monkeypatch, {"organic_results": [{"link": LEVER}]})
    assert (jobs, skipped) == ([], 1)


@pytest.mark.parametrize(
    "reply", [{"error": "Something else"}, ["organic_results"], {"organic_results": "x"}]
)
def test_unexpected_response_raises(monkeypatch: pytest.MonkeyPatch, reply: Any) -> None:
    with pytest.raises(xray.XrayError, match="unexpected"):
        run(monkeypatch, reply)


def test_failed_second_page_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def reply(params: dict[str, str]) -> Any:
        if params["start"] == "10":
            raise http_error(429, {"error": "Your account has run out of searches."})
        return postings(10)

    with pytest.raises(xray.XrayError, match="HTTP 429: Your account has run out of searches."):
        run(monkeypatch, reply)


def test_http_error_explains_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(params: dict[str, str]) -> Any:
        raise http_error(401, {"error": f"Invalid API key {KEY}."})

    with caplog.at_level(logging.DEBUG), pytest.raises(xray.XrayError) as error:
        run(monkeypatch, fail)
    assert str(error.value) == "SerpApi request failed: HTTP 401: Invalid API key <key>."
    assert error.value.__cause__ is None and error.value.__suppress_context__
    assert KEY not in caplog.text + str(error.value)


def test_http_error_without_json_body(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(params: dict[str, str]) -> Any:
        raise HTTPError(xray._SEARCH_URL, 503, "x", {}, io.BytesIO(b"<html>"))  # type: ignore[arg-type]

    with pytest.raises(xray.XrayError, match=r"^SerpApi request failed: HTTP 503$"):
        run(monkeypatch, fail)


def test_network_error_hides_details(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(params: dict[str, str]) -> Any:
        raise URLError(f"failed for api_key={KEY}")

    with pytest.raises(xray.XrayError) as error:
        run(monkeypatch, fail)
    assert str(error.value) == "SerpApi request failed: URLError"


def test_bad_json_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def bad(params: dict[str, str]) -> Any:
        return json.loads("<html>")

    with pytest.raises(xray.XrayError, match="JSONDecodeError"):
        run(monkeypatch, bad)


def test_long_query_warns(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    run(monkeypatch, NO_RESULTS, XrayQuery(" ".join(["word"] * 33), "", 20))
    assert "over 32 words" in caplog.text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3 days ago", "2026-11-28"),
        ("1 week ago", "2026-11-24"),
        ("5 hours ago", "2026-12-01"),
        ("Nov 25, 2026", "2026-11-25"),
        ("", None),
        ("yesterday-ish", None),
    ],
)
def test_posted_date(text: str, expected: str | None) -> None:
    assert xray.posted_date(text, date(2026, 12, 1)) == expected
