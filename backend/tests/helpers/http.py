"""Fake transport and resolver for connector tests. Nothing here opens a socket."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from connectors.http import HttpRequest, HttpResponse

PUBLIC_IP = "93.184.216.34"
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "job_sources"

Route = HttpResponse | Exception | Callable[[HttpRequest], HttpResponse]


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name: str) -> Any:
    return json.loads(fixture_text(name))


def json_response(url: str, data: Any, status: int = 200) -> HttpResponse:
    return HttpResponse(
        status=status, url=url, body=json.dumps(data).encode(), headers={"content-type": "application/json"}
    )


def html_response(url: str, text: str, status: int = 200) -> HttpResponse:
    return HttpResponse(
        status=status, url=url, body=text.encode(), headers={"content-type": "text/html; charset=utf-8"}
    )


def redirect(url: str, location: str, status: int = 302) -> HttpResponse:
    return HttpResponse(status=status, url=url, headers={"location": location})


class FakeTransport:
    """Maps exact (normalized) URLs to responses. Unknown URLs get a 404. Records every request."""

    def __init__(self, routes: dict[str, Route] | None = None) -> None:
        self.routes: dict[str, Route] = dict(routes or {})
        self.requests: list[HttpRequest] = []

    def __call__(self, request: HttpRequest) -> HttpResponse:
        self.requests.append(request)
        route = self.routes.get(request.url)
        if route is None:
            return HttpResponse(status=404, url=request.url)
        if isinstance(route, Exception):
            raise route
        if callable(route):
            return route(request)
        return route

    @property
    def urls(self) -> list[str]:
        return [r.url for r in self.requests]


def fake_resolver(overrides: dict[str, list[str]] | None = None) -> Callable[[str, int], list[str]]:
    """Every host resolves to a public documentation address unless overridden."""

    def resolve(hostname: str, port: int) -> list[str]:
        return list((overrides or {}).get(hostname, [PUBLIC_IP]))

    return resolve
