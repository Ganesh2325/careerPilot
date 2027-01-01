"""Duplicate detection for job listings. Pure Python; no Django imports.

Exact duplicates (same canonical URL, same ATS job id, or same source reference) are merged
automatically. Probable duplicates (same company and title with very similar descriptions)
are only recorded for the user to confirm; they are never merged automatically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from connectors.job_sources.ats_urls import AtsJobId, extract_ats_id

__all__ = [
    "AtsJobId",
    "DedupCandidate",
    "DuplicateDecision",
    "DuplicateKind",
    "canonicalize_url",
    "classify_pair",
    "description_similarity",
    "extract_ats_id",
    "normalize_company",
    "normalize_location",
    "normalize_title",
]

TRACKING_PARAMS = frozenset({"gh_src", "lever-source", "lever-origin", "gclid", "fbclid", "trk"})
# Usually tracking ("?ref=linkedin"), but some sites put the requisition number in them ("?ref=REQ-42").
AMBIGUOUS_PARAMS = frozenset({"source", "src", "ref"})
_DEFAULT_PORTS = {"http": 80, "https": 443}

PROBABLE_SAME_LOCATION_THRESHOLD = 0.8
PROBABLE_ANY_LOCATION_THRESHOLD = 0.9


def _is_tracking(name: str, value: str) -> bool:
    key = name.lower()
    if key in AMBIGUOUS_PARAMS:
        return not (len(value) >= 4 and any(c.isdigit() for c in value))
    return key.startswith("utm_") or key in TRACKING_PARAMS


def canonicalize_url(url: str) -> str:
    """Stable form of a job URL for equality checks. Returns "" for empty or unparseable input."""
    text = url.strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return ""
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().removeprefix("www.")
    if not scheme or not host:
        return ""
    netloc = host if port is None or port == _DEFAULT_PORTS.get(scheme) else f"{host}:{port}"
    path = parts.path.rstrip("/")
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k, v))
    # Single-page career sites route by fragment ("#/jobs/42"); other fragments are page anchors.
    fragment = parts.fragment if parts.fragment.startswith(("/", "!")) else ""
    return urlunsplit((scheme, netloc, path, urlencode(query), fragment))


_LEGAL_SUFFIXES: tuple[tuple[str, ...], ...] = (
    ("private", "limited"),
    ("pvt", "ltd"),
    ("pte", "ltd"),
    ("inc",),
    ("incorporated",),
    ("llc",),
    ("llp",),
    ("ltd",),
    ("limited",),
    ("pvt",),
    ("private",),
    ("corp",),
    ("corporation",),
    ("gmbh",),
    ("plc",),
)


def normalize_company(name: str) -> str:
    """Lowercase, drop punctuation and trailing legal-form words (Inc, Pvt Ltd, GmbH...).

    Descriptive words such as "Technologies" or "Solutions" are kept: they distinguish companies.
    """
    text = name.lower().replace("&", " and ")
    tokens = re.findall(r"[a-z0-9]+", text)
    changed = True
    while changed and len(tokens) > 1:
        changed = False
        for suffix in _LEGAL_SUFFIXES:
            n = len(suffix)
            if len(tokens) > n and tuple(tokens[-n:]) == suffix:
                tokens = tokens[:-n]
                changed = True
                break
    return " ".join(tokens)


_TITLE_ABBREVIATIONS = {
    "sr": "senior",
    "snr": "senior",
    "jr": "junior",
    "sde": "software development engineer",
    "swe": "software engineer",
    "dev": "developer",
    "eng": "engineer",
    "engr": "engineer",
    "mgr": "manager",
}
_WORK_MODE_SUFFIX = re.compile(r"\s+[-–—|]\s*(remote|hybrid|on-?site|work from home)\s*$", re.IGNORECASE)


def normalize_title(title: str) -> str:
    """Comparable title: lowercase, abbreviations expanded, "(Remote)"-style annotations removed."""
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title)
    text = _WORK_MODE_SUFFIX.sub("", text).lower()
    tokens = re.findall(r"[a-z0-9+#]+(?:\.[a-z0-9]+)*", text)
    expanded = [_TITLE_ABBREVIATIONS.get(t.rstrip("."), t) for t in tokens]
    return " ".join(expanded)


_LOCATION_ALIASES = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "madras": "chennai"}


def normalize_location(text: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(_LOCATION_ALIASES.get(t, t) for t in tokens)


def _shingles(text: str, size: int = 3) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.lower())
    if len(words) < size:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def description_similarity(a: str, b: str) -> float:
    """Jaccard similarity of word 3-grams, 0.0 to 1.0. Two empty descriptions score 0.0."""
    left, right = _shingles(a), _shingles(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


class DuplicateKind(StrEnum):
    EXACT = "exact"
    PROBABLE = "probable"
    DISTINCT = "distinct"


@dataclass(frozen=True)
class DuplicateDecision:
    kind: DuplicateKind
    score: float
    reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DedupCandidate:
    """The fields duplicate detection looks at. Build with ``DedupCandidate.build``."""

    source_key: str
    external_id: str
    canonical_url: str
    ats_key: str  # "provider:job_id" or ""
    company_key: str
    title_key: str
    location_key: str
    description_text: str

    @classmethod
    def build(
        cls,
        *,
        source_key: str,
        external_id: str,
        url: str,
        company_name: str,
        title: str,
        location_text: str,
        description_text: str,
        alt_urls: tuple[str, ...] = (),
    ) -> DedupCandidate:
        ats = None
        for candidate in (url, *alt_urls):
            ats = extract_ats_id(candidate)
            if ats is not None:
                break
        return cls(
            source_key=source_key,
            external_id=external_id,
            canonical_url=canonicalize_url(url),
            ats_key=f"{ats.provider}:{ats.job_id}" if ats else "",
            company_key=normalize_company(company_name),
            title_key=normalize_title(title),
            location_key=normalize_location(location_text),
            description_text=description_text,
        )


def classify_pair(a: DedupCandidate, b: DedupCandidate) -> DuplicateDecision:
    if a.external_id and a.source_key == b.source_key and a.external_id == b.external_id:
        return DuplicateDecision(DuplicateKind.EXACT, 1.0, ["same_source_reference"])
    if a.canonical_url and a.canonical_url == b.canonical_url:
        return DuplicateDecision(DuplicateKind.EXACT, 1.0, ["same_canonical_url"])
    if a.ats_key and a.ats_key == b.ats_key:
        return DuplicateDecision(DuplicateKind.EXACT, 1.0, ["same_ats_job_id"])
    if not a.company_key or a.company_key != b.company_key or not a.title_key or a.title_key != b.title_key:
        return DuplicateDecision(DuplicateKind.DISTINCT, 0.0)

    similarity = round(description_similarity(a.description_text, b.description_text), 3)
    reasons = ["same_company", "same_title"]
    if a.location_key == b.location_key and similarity >= PROBABLE_SAME_LOCATION_THRESHOLD:
        return DuplicateDecision(DuplicateKind.PROBABLE, similarity, [*reasons, "same_location", "similar_description"])
    if similarity >= PROBABLE_ANY_LOCATION_THRESHOLD:
        return DuplicateDecision(DuplicateKind.PROBABLE, similarity, [*reasons, "very_similar_description"])
    return DuplicateDecision(DuplicateKind.DISTINCT, similarity)
