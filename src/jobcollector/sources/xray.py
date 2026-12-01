"""Collect ATS postings from one Google X-ray search, run through SerpApi."""

import html
import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from jobcollector.models import Job
from jobcollector.sources import ats_urls
from jobcollector.sources.xray_config import XrayQuery

logger = logging.getLogger(__name__)

_SEARCH_URL = "https://serpapi.com/search.json"
_TIMEOUT_SECONDS = 60
# Google returns 10 results per page; each page is one SerpApi search.
_PAGE_SIZE = 10
_NO_RESULTS = "hasn't returned any results"
_MAX_WORDS = 32  # Google ignores words past about this many
_SEPARATOR = re.compile(r"\s+[|@–—-]\s+")  # "|", "@", en/em dash, hyphen
_APPLICATION_FOR = re.compile(r"^job application for\s+(.+?)(?:\s+at\s+.+)?$", re.IGNORECASE)
_AGO = re.compile(r"^(\d+)\s+(minute|hour|day|week|month)s?\s+ago$", re.IGNORECASE)
_DAYS_PER = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30}
_SITE_WORDS = re.compile(
    r"\b(?:careers|jobs at|smartrecruiters|workday|myworkdayjobs|lever|greenhouse|ashby)\b",
    re.IGNORECASE,
)


class XrayError(Exception):
    """The search failed or returned something unusable."""


def collect(api_key: str, query: XrayQuery) -> tuple[list[Job], int]:
    """Return the postings found and how many hits were not ATS postings."""
    if len(query.q.split()) > _MAX_WORDS:
        logger.warning("X-ray query has over %d words; Google may ignore the rest", _MAX_WORDS)
    hits: list[Any] = []
    for page in range(1, -(-query.num // _PAGE_SIZE) + 1):
        page_hits = _fetch_page(api_key, query, page)
        hits.extend(page_hits)
        if len(page_hits) < _PAGE_SIZE:
            break
    jobs: dict[str, Job] = {}
    skipped = 0
    for hit in hits[: query.num]:
        job = _parse(hit)
        if job is None:
            skipped += 1
        elif job.external_id not in jobs:
            jobs[str(job.external_id)] = job
    return list(jobs.values()), skipped


def _fetch_page(api_key: str, query: XrayQuery, page: int) -> list[Any]:
    params: dict[str, str] = {
        "engine": "google",
        "q": query.q,
        "google_domain": "google.ca",
        "gl": "ca",
        "nfpr": "1",  # else Google may "correct" the query and drop its site: terms
        "num": str(_PAGE_SIZE),
        "start": str((page - 1) * _PAGE_SIZE),
    }
    if query.tbs:
        params["tbs"] = query.tbs
    try:
        payload = _get_json({**params, "api_key": api_key})
    except HTTPError as error:
        detail = _error_message(error, api_key)
        raise XrayError(f"SerpApi request failed: HTTP {error.code}{detail}") from None
    except (OSError, ValueError) as error:
        # Never include the URL or the error text: the URL contains the API key.
        raise XrayError(f"SerpApi request failed: {type(error).__name__}") from None
    if not isinstance(payload, dict):
        raise XrayError("unexpected SerpApi response")
    hits = payload.get("organic_results")
    if hits is None and _NO_RESULTS in str(payload.get("error", "")):
        return []
    if not isinstance(hits, list):
        raise XrayError("unexpected SerpApi response")
    return hits


def _get_json(params: dict[str, str]) -> Any:
    request = Request(f"{_SEARCH_URL}?{urlencode(params)}", headers={"Accept": "application/json"})
    with urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
        return json.load(response)


def _error_message(error: HTTPError, api_key: str) -> str:
    """Return SerpApi's own explanation, such as "Invalid API key", if it gave one."""
    try:
        message = str(json.loads(error.read(2000)).get("error") or "")
    except (OSError, ValueError, AttributeError):
        return ""
    message = " ".join(message.replace(api_key, "<key>").split())[:200]
    return f": {message}" if message else ""


def _parse(hit: Any) -> Job | None:
    if not isinstance(hit, dict):
        return None
    link = ats_urls.parse(str(hit.get("link") or ""))
    if link is None:
        return None
    company = _company_name(link.company)
    title = _clean_title(_clean(str(hit.get("title") or "")), company)
    if not title:
        return None
    return Job(
        source="xray",
        title=title,
        company=company,
        location="",  # search results do not say reliably; the scorer judges it
        url=link.canonical_url,
        external_id=link.external_id,
        description=_clean(str(hit.get("snippet") or "")),
        posted=posted_date(str(hit.get("date") or ""), date.today()),
    )


def posted_date(text: str, today: date) -> str | None:
    """Turn Google's "3 days ago" or "Nov 25, 2026" into an ISO date, if possible."""
    text = " ".join(text.split())
    if match := _AGO.match(text):
        days = int(match[1]) * _DAYS_PER[match[2].lower()]
        return (today - timedelta(days=days)).isoformat()
    for layout in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, layout).date().isoformat()
        except ValueError:
            pass
    return None


def _company_name(slug: str) -> str:
    """Turn a URL slug such as "acme-corp" into "Acme Corp"."""
    name = " ".join(slug.replace("-", " ").replace("_", " ").split())
    return name.title() if name.islower() else name


def _clean_title(title: str, company: str) -> str:
    """Remove the company and site names that search results add to titles."""
    title = title.removesuffix("...").removesuffix("…").strip()
    if match := _APPLICATION_FOR.match(title):
        return match[1]
    squashed = _squash(company)
    kept = [
        part
        for part in _SEPARATOR.split(title)
        if _squash(part) != squashed and not _SITE_WORDS.search(part)
    ]
    return " - ".join(kept) if kept else title


def _squash(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _clean(text: str) -> str:
    return " ".join(html.unescape(text).split())
