"""Recognize job URLs hosted by supported applicant tracking systems.

Only URL shapes the providers publish are recognized (hosted job pages and their API
endpoints). Nothing here fetches anything.
"""

from __future__ import annotations

import re
from typing import NamedTuple
from urllib.parse import parse_qs, unquote, urlsplit


class AtsJobId(NamedTuple):
    provider: str
    board: str | None  # None when the URL carries only the job id (Greenhouse ``gh_jid`` on a company site)
    job_id: str


_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_SEGMENT = r"[^/?#]+"

_GREENHOUSE_HOSTS = {
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "boards.eu.greenhouse.io",
    "job-boards.eu.greenhouse.io",
}
_GREENHOUSE_PATH = re.compile(rf"^/(?P<board>{_SEGMENT})/jobs/(?P<id>\d+)/?$")
_GREENHOUSE_API_PATH = re.compile(rf"^/v1/boards/(?P<board>{_SEGMENT})/jobs/(?P<id>\d+)/?$")
_LEVER_HOSTS = {"jobs.lever.co", "jobs.eu.lever.co"}
_LEVER_PATH = re.compile(rf"^/(?P<board>{_SEGMENT})/(?P<id>{_UUID})(?:/apply)?/?$")
_LEVER_API_PATH = re.compile(rf"^/v0/postings/(?P<board>{_SEGMENT})/(?P<id>{_UUID})/?$")
_ASHBY_PATH = re.compile(rf"^/(?P<board>{_SEGMENT})/(?P<id>{_UUID})(?:/application)?/?$")


def extract_ats_id(url: str) -> AtsJobId | None:
    """Return (provider, board, job_id) for a Greenhouse, Lever, or Ashby job URL, else None."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path

    if host in _GREENHOUSE_HOSTS:
        if path.rstrip("/") == "/embed/job_app":
            query = parse_qs(parts.query)
            board, token = query.get("for", [None])[0], query.get("token", [None])[0]
            if board and token and token.isdigit():
                return AtsJobId("greenhouse", unquote(board), token)
        if match := _GREENHOUSE_PATH.match(path):
            return AtsJobId("greenhouse", unquote(match["board"]), match["id"])
    if host == "boards-api.greenhouse.io" and (match := _GREENHOUSE_API_PATH.match(path)):
        return AtsJobId("greenhouse", unquote(match["board"]), match["id"])
    if host in _LEVER_HOSTS and (match := _LEVER_PATH.match(path)):
        return AtsJobId("lever", unquote(match["board"]), match["id"].lower())
    if host in {"api.lever.co", "api.eu.lever.co"} and (match := _LEVER_API_PATH.match(path)):
        return AtsJobId("lever", unquote(match["board"]), match["id"].lower())
    if host == "jobs.ashbyhq.com" and (match := _ASHBY_PATH.match(path)):
        return AtsJobId("ashby", unquote(match["board"]), match["id"].lower())

    # Company career sites that embed a Greenhouse board pass the job id as gh_jid.
    gh_jid = parse_qs(parts.query).get("gh_jid", [""])[0]
    if gh_jid.isdigit():
        return AtsJobId("greenhouse", None, gh_jid)
    return None
