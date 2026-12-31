"""Turn tool schemas into search arguments, and tool results into jobs.

Servers name things differently, so both directions match on common field names.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from .base import NormalizedJob, parse_iso_datetime

QUERY_KEYS = (
    "query", "q", "keywords", "keyword", "search", "searchquery", "searchterm", "role", "roles", "jobtitle",
    "jobtitles", "title", "titles", "titlesearch", "titlekeywords", "queries", "searchqueries", "position",
    "positions", "description", "prompt", "jobtitleor", "tag",
)  # fmt: skip
LOCATION_KEYS = ("location", "locations", "place", "city", "locationsearch", "locationkeywords", "near", "country")
LIMIT_KEYS = ("limit", "maxitems", "maxresults", "maxjobs", "results", "count", "pagesize", "perpage")
COUNTRY_CODE_KEYS = ("jobcountrycodeor",)
COUNTRY_CODES = {"india": "IN", "united states": "US", "usa": "US", "united kingdom": "GB", "uk": "GB"}
AGE_KEYS = ("postedatmaxagedays", "postedwithindays", "maxdaysold", "maxagedays", "postedwithin", "daysold")


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def _find(properties: dict[str, Any], wanted: tuple[str, ...]) -> str | None:
    by_key = {_key(name): name for name in properties}
    return next((by_key[w] for w in wanted if w in by_key), None)


def _shaped(schema: Any, values: list[str]) -> Any:
    kind = schema.get("type") if isinstance(schema, dict) else None
    return values if kind == "array" or (isinstance(kind, list) and "array" in kind) else values[0]


def build_arguments(
    schema: Any, *, role: str, roles: list[str], location: str, limit: int, days: int | None
) -> dict[str, Any] | None:
    """Arguments for a search tool, or None when it cannot be searched with a role."""
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict):
        return None
    query_name = _find(properties, QUERY_KEYS)
    if query_name is None:
        return None
    arguments: dict[str, Any] = {query_name: _shaped(properties[query_name], [role])}
    if isinstance(arguments[query_name], list):
        arguments[query_name] = roles
    if location and (name := _find(properties, LOCATION_KEYS)):
        arguments[name] = _shaped(properties[name], [location])
    if name := _find(properties, LIMIT_KEYS):
        bounds = properties[name] if isinstance(properties[name], dict) else {}
        high, low = bounds.get("maximum"), bounds.get("minimum")
        value = min(limit, high) if isinstance(high, int) else limit
        arguments[name] = max(value, low) if isinstance(low, int) else value
    if days and (name := _find(properties, AGE_KEYS)) and properties[name].get("type") in ("integer", "number"):
        arguments[name] = days
    # Some servers filter by country code, and require a posting age to keep the search bounded.
    if name := _find(properties, COUNTRY_CODE_KEYS):
        codes = [code for word, code in COUNTRY_CODES.items() if re.search(rf"\b{word}\b", location.lower())]
        if codes:
            arguments[name] = codes[:1]
        if age := _find(properties, ("postedatmaxagedays",)):
            arguments.setdefault(age, days or 30)
    required = schema.get("required") or []
    return arguments if all(r in arguments or "default" in (properties.get(r) or {}) for r in required) else None


# Results ---------------------------------------------------------------------------------------


def payloads(result: dict[str, Any]) -> Iterator[Any]:
    """Every JSON value a tool result carries: structured content, then JSON inside text blocks."""
    if result.get("structuredContent") is not None:
        yield result["structuredContent"]
    for block in result.get("content") or []:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        text = str(block.get("text", "")).strip()
        fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        for candidate in (text, fenced.group(1) if fenced else ""):
            try:
                yield json.loads(candidate)
                break
            except ValueError:
                continue


def _first(item: dict[str, Any], *names: str) -> Any:
    by_key = {_key(k): v for k, v in item.items()}
    return next((by_key[n] for n in names if by_key.get(n) not in (None, "", [], {})), None)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return _text(_first(value, "name", "displayname", "title", "text"))
    if isinstance(value, list):
        return "; ".join(t for t in (_text(v) for v in value[:4]) if t)
    return ""


def _date(value: Any, now: datetime) -> datetime | None:
    if isinstance(value, int | float) and value > 0:
        return datetime.fromtimestamp(value / 1000 if value > 10_000_000_000 else value, tz=UTC)
    if isinstance(value, str) and (ago := re.fullmatch(r"\s*(\d+)\s*(hour|day|week)s?\s+ago\s*", value)):
        hours = {"hour": 1, "day": 24, "week": 168}[ago.group(2)]
        return now - timedelta(hours=hours * int(ago.group(1)))
    return parse_iso_datetime(value)


def parse_job(item: dict[str, Any], *, source_key: str, now: datetime) -> NormalizedJob | None:
    title = _text(_first(item, "title", "jobtitle", "position", "positiontitle"))
    url = _text(
        _first(
            item,
            "applyurl",
            "url",
            "joburl",
            "applicationurl",
            "externalurl",
            "link",
            "applylink",
            "finalurl",
            "detailspageurl",
        )
    )
    if not title or not url.lower().startswith(("https://", "http://")):
        return None
    company = _text(_first(item, "companyname", "company", "organization", "employer", "hiringorganization"))
    location = _text(
        _first(item, "location", "locations", "locationtext", "locationsderived", "city", "joblocation", "jobgeo")
    )
    remote = _first(item, "remote", "isremote", "remotederived") is True or "remote" in location.lower()
    external = _text(_first(item, "id", "jobid")) or hashlib.sha256(url.encode()).hexdigest()[:32]
    salary = _first(item, "salary", "salarytext", "salarystring", "compensation", "pay")
    return NormalizedJob(
        source_key=source_key,
        external_id=external[:190],
        title=title[:300],
        company_name=company[:200] or "Unknown company",
        location_text=(location or ("Remote" if remote else ""))[:300],
        description_html_or_text=_text(
            _first(item, "descriptiontext", "description", "descriptionhtml", "summary", "snippet")
        ),
        apply_url=url,
        source_url=url,
        posted_at=_date(
            _first(item, "postedat", "dateposted", "publishedat", "posteddate", "posted", "createdat", "pubdate"), now
        ),
        employment_type=_text(_first(item, "employmenttype", "jobtype", "type")) or None,
        raw_compensation_text=salary.strip() if isinstance(salary, str) else None,
        is_remote=True if remote else None,
        work_mode_hint="remote" if remote else None,
        raw=item,
    )


def find_jobs(value: Any, *, source_key: str, now: datetime, depth: int = 0) -> list[NormalizedJob]:
    """Jobs from the first list in ``value`` that holds job-like objects."""
    if depth > 4:
        return []
    if isinstance(value, list):
        jobs = [
            j for item in value if isinstance(item, dict) and (j := parse_job(item, source_key=source_key, now=now))
        ]
        if jobs:
            return jobs
        children: list[Any] = value
    elif isinstance(value, dict):
        children = list(value.values())
    else:
        return []
    for child in children:
        if jobs := find_jobs(child, source_key=source_key, now=now, depth=depth + 1):
            return jobs
    return []


def dataset_id(value: Any, depth: int = 0) -> str | None:
    """Apify returns large outputs as a dataset to fetch separately."""
    if isinstance(value, dict) and depth <= 3:
        found = value.get("datasetId") or value.get("defaultDatasetId")
        if isinstance(found, str) and re.fullmatch(r"[A-Za-z0-9~_-]{5,60}", found):
            return found
        return next((d for v in value.values() if (d := dataset_id(v, depth + 1))), None)
    return None
