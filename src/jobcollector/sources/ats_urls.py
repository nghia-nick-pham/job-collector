"""Recognize job-posting URLs on applicant tracking systems (ATS)."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_SEGMENT = r"[^/?#]+"

# Each pattern matches host + path from the start; the match itself is the
# canonical URL, so query strings and suffixes such as /apply are dropped.
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "workday",
        # The last path segment (slug and requisition id) is unique per career site.
        re.compile(
            rf"(?P<company>[a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com"
            rf"(?:/[a-z]{{2}}-[A-Z]{{2}})?/(?P<site>{_SEGMENT})/job/"
            rf"(?:{_SEGMENT}/)?(?P<id>{_SEGMENT})"
        ),
    ),
    (
        "smartrecruiters",
        re.compile(rf"jobs\.smartrecruiters\.com/(?P<company>{_SEGMENT})/(?P<id>\d+)(?:-[^/?#]*)?"),
    ),
    (
        "greenhouse",
        re.compile(
            rf"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?P<company>{_SEGMENT})/jobs/(?P<id>\d+)"
        ),
    ),
    ("lever", re.compile(rf"jobs(?:\.eu)?\.lever\.co/(?P<company>{_SEGMENT})/(?P<id>{_UUID})")),
    ("ashby", re.compile(rf"jobs\.ashbyhq\.com/(?P<company>{_SEGMENT})/(?P<id>{_UUID})")),
)


@dataclass(frozen=True)
class AtsLink:
    ats: str
    company: str  # the company's slug or tenant in the URL
    posting_id: str
    canonical_url: str

    @property
    def external_id(self) -> str:
        return f"{self.ats}:{self.company.casefold()}:{self.posting_id}"


def parse(url: str) -> AtsLink | None:
    """Return the posting a URL points to, or None for any other page."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    target = f"{parts.netloc.lower().removeprefix('www.')}{parts.path}"
    for ats, pattern in _PATTERNS:
        match = pattern.match(target)
        if match is None:
            continue
        posting_id = match["id"]
        if ats == "workday":
            # Workday ignores case in these paths: MFCJH_Jobs and mfcjh_jobs are one site.
            posting_id = f"{match['site']}/{posting_id}".casefold()
        return AtsLink(ats, match["company"], posting_id, f"https://{match.group(0)}")
    return None
