"""Read the hand-written Google X-ray query from config.yaml."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

_DEFAULT_RECENCY = "qdr:w"
_DEFAULT_RESULTS = 20


@dataclass(frozen=True)
class XrayQuery:
    q: str
    tbs: str  # Google time filter such as "qdr:w"; empty means any time
    num: int


def load_query(config: Mapping[str, Any]) -> XrayQuery | None:
    """Return the query, or None if there is no xray section.

    `xray.query` is a raw query string or a Google search URL pasted from the
    browser; a URL's own tbs overrides `xray.recency`. Raise ValueError if a
    value is unusable.
    """
    section = config.get("xray")
    if section is None:
        return None
    if not isinstance(section, Mapping):
        raise ValueError("config.yaml: xray must be a mapping")
    query = section.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("config.yaml: xray.query must be a non-empty string")
    recency = section.get("recency", _DEFAULT_RECENCY)
    if recency is None:
        recency = ""
    if not isinstance(recency, str):
        raise ValueError("config.yaml: xray.recency must be a string such as qdr:w")
    num = section.get("results", _DEFAULT_RESULTS)
    if isinstance(num, bool) or not isinstance(num, int) or not 1 <= num <= 100:
        raise ValueError("config.yaml: xray.results must be a whole number from 1 to 100")
    q, tbs = _from_url(query.strip()) if _is_url(query) else (query.strip(), None)
    return XrayQuery(q, recency.strip() if tbs is None else tbs, num)


def _is_url(text: str) -> bool:
    return text.strip().lower().startswith(("http://", "https://"))


def _from_url(url: str) -> tuple[str, str | None]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not (host == "google.com" or host.startswith(("google.", "www.google."))):
        raise ValueError("config.yaml: xray.query URL must be a Google search URL")
    if parts.path != "/search":
        raise ValueError("config.yaml: xray.query URL must be a Google search URL")
    params = parse_qs(parts.query)
    q = (params.get("q") or [""])[0].strip()
    if not q:
        raise ValueError("config.yaml: xray.query URL has no q= search terms")
    tbs = params.get("tbs")
    return q, tbs[0].strip() if tbs else None
