"""The one outbound HTTP client for connectors.

Every URL, including every redirect hop, is checked with ``validate_public_url`` before a
connection is made. The default transport connects to the address that validation
resolved (not a second DNS lookup), so a DNS rebinding answer cannot redirect the
request to a private network. Responses are capped in size and time.

The transport is injectable. Tests pass a fake transport and resolver, so no test
touches the network.
"""

from __future__ import annotations

import http.client
import json
import socket
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from common.security.url_safety import Resolver, UnsafeUrlError, system_resolver, validate_public_url

USER_AGENT = "CareerPilotBot/0.1 (+https://github.com/Ganesh2325/careerPilot)"
DEFAULT_TIMEOUT = 15.0
DEFAULT_MAX_BYTES = 15 * 1024 * 1024
DEFAULT_MAX_REDIRECTS = 3
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class HttpClientError(Exception):
    """A request that did not produce a usable response.

    ``code`` is stable and safe to show; ``retryable`` says whether trying again later can help.
    """

    def __init__(self, code: str, message: str, *, retryable: bool = False, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status = status


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    host: str
    port: int
    addresses: tuple[str, ...]
    headers: Mapping[str, str]
    timeout: float
    max_bytes: int
    body: bytes | None = None


@dataclass(frozen=True)
class HttpResponse:
    status: int
    url: str
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())

    def text(self) -> str:
        content_type = self.header("content-type") or ""
        charset = "utf-8"
        for part in content_type.split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset" and value:
                charset = value.strip("\"'")
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


Transport = Callable[[HttpRequest], HttpResponse]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, *, address: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, *, address: str, timeout: float) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=self._tls)
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        # Certificate and host name are verified against the requested host, not the IP.
        self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)


def default_transport(request: HttpRequest) -> HttpResponse:
    """Standard-library transport that connects to the pre-validated addresses.

    Each address is tried in turn, IPv4 first: many home networks resolve IPv6 addresses they cannot reach.
    """
    addresses = sorted(request.addresses, key=lambda a: ":" in a)
    if request.method != "GET":
        addresses = addresses[:1]
    for address in addresses[:-1]:
        try:
            return _request_via(request, address)
        except HttpClientError as exc:
            if exc.code not in {"connection_failed", "timeout"}:
                raise
    return _request_via(request, addresses[-1])


def _request_via(request: HttpRequest, address: str) -> HttpResponse:
    parts = urlsplit(request.url)
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    conn: http.client.HTTPConnection
    if parts.scheme == "https":
        conn = _PinnedHTTPSConnection(request.host, request.port, address=address, timeout=request.timeout)
    else:
        conn = _PinnedHTTPConnection(request.host, request.port, address=address, timeout=request.timeout)
    try:
        conn.request(request.method, target, body=request.body, headers=dict(request.headers))
        response = conn.getresponse()
        if "text/event-stream" in (response.getheader("content-type") or ""):
            body = _read_reply_stream(response, request.max_bytes)
        else:
            body = response.read(request.max_bytes + 1)
        if len(body) > request.max_bytes:
            raise HttpClientError("response_too_large", "The response is larger than the allowed limit.")
        headers = {name.lower(): value for name, value in response.getheaders()}
        return HttpResponse(status=response.status, url=request.url, body=body, headers=headers)
    except TimeoutError as exc:
        raise HttpClientError("timeout", "The source did not respond in time.", retryable=True) from exc
    except ssl.SSLError as exc:
        raise HttpClientError("tls_error", "A secure connection could not be established.") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise HttpClientError("connection_failed", "Could not connect to the source.", retryable=True) from exc
    finally:
        conn.close()


def _read_reply_stream(response: http.client.HTTPResponse, max_bytes: int) -> bytes:
    """Read server-sent events up to the JSON-RPC reply; some servers keep the stream open afterwards."""
    received, replied = bytearray(), False
    while len(received) <= max_bytes:
        line = response.readline(max_bytes + 1)
        if not line:
            break
        received += line
        if line.startswith(b"data:") and (b'"result"' in line or b'"error"' in line):
            replied = True
        elif replied and not line.strip():
            break
    return bytes(received)


class SafeHttpClient:
    def __init__(
        self,
        *,
        transport: Transport | None = None,
        resolver: Resolver = system_resolver,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        user_agent: str = USER_AGENT,
        require_https: bool = True,
    ) -> None:
        self._transport = transport or default_transport
        self._resolver = resolver
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.max_redirects = max_redirects
        self.user_agent = user_agent
        self.require_https = require_https

    def with_options(self, *, require_https: bool) -> SafeHttpClient:
        return SafeHttpClient(
            transport=self._transport,
            resolver=self._resolver,
            timeout=self.timeout,
            max_bytes=self.max_bytes,
            max_redirects=self.max_redirects,
            user_agent=self.user_agent,
            require_https=require_https,
        )

    def _check(self, url: str) -> tuple[str, str, int, tuple[str, ...]]:
        try:
            safe = validate_public_url(url, resolver=self._resolver)
        except UnsafeUrlError as exc:
            raise HttpClientError("unsafe_url", str(exc)) from exc
        if self.require_https and urlsplit(safe.url).scheme != "https":
            raise HttpClientError("https_required", "Only https URLs are fetched from this source.")
        return safe.url, safe.hostname, safe.port, safe.addresses

    def get(self, url: str, *, accept: str = "application/json") -> HttpResponse:
        """GET with manual redirect handling; each hop is validated again."""
        current = url
        for _hop in range(self.max_redirects + 1):
            safe_url, host, port, addresses = self._check(current)
            request = HttpRequest(
                method="GET",
                url=safe_url,
                host=host,
                port=port,
                addresses=addresses,
                headers={"User-Agent": self.user_agent, "Accept": accept, "Accept-Encoding": "identity"},
                timeout=self.timeout,
                max_bytes=self.max_bytes,
            )
            response = self._transport(request)
            if len(response.body) > self.max_bytes:
                raise HttpClientError("response_too_large", "The response is larger than the allowed limit.")
            if response.status in REDIRECT_STATUSES:
                location = response.header("location")
                if not location:
                    raise HttpClientError("invalid_redirect", "The source sent a redirect without a location.")
                current = urljoin(safe_url, location)
                continue
            return response
        raise HttpClientError("too_many_redirects", "The source redirected too many times.")

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        """POST without following redirects, so a token is only ever sent to the host asked for."""
        safe_url, host, port, addresses = self._check(url)
        response = self._transport(
            HttpRequest(
                method="POST",
                url=safe_url,
                host=host,
                port=port,
                addresses=addresses,
                headers={"User-Agent": self.user_agent, "Accept-Encoding": "identity", **headers},
                timeout=self.timeout,
                max_bytes=self.max_bytes,
                body=body,
            )
        )
        if len(response.body) > self.max_bytes:
            raise HttpClientError("response_too_large", "The response is larger than the allowed limit.")
        return response

    def get_json(self, url: str) -> Any:
        response = self.get(url, accept="application/json")
        if response.status != 200:
            raise HttpClientError(
                "http_error",
                f"The source answered with HTTP {response.status}.",
                retryable=response.status == 429 or response.status >= 500,
                status=response.status,
            )
        try:
            return json.loads(response.body)
        except (ValueError, UnicodeDecodeError) as exc:
            raise HttpClientError("invalid_json", "The source returned data that is not valid JSON.") from exc
