"""Validation for user-supplied and external URLs before the server fetches them.

Blocks server-side request forgery: only http/https on standard ports, no embedded
credentials, and every resolved address must be publicly routable.

Validation alone does not stop DNS rebinding. The HTTP client that performs the fetch
(Phase 2) must connect to one of the addresses returned here and re-validate every
redirect target with this function.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

Resolver = Callable[[str, int], Sequence[str]]

ALLOWED_SCHEMES = frozenset({"http", "https"})
DEFAULT_PORTS = {"http": 80, "https": 443}
MAX_URL_LENGTH = 2048
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa")


class UnsafeUrlError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SafeUrl:
    url: str
    hostname: str
    port: int
    addresses: tuple[str, ...]


def system_resolver(hostname: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    return sorted({str(info[4][0]) for info in infos})


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def validate_public_url(
    raw_url: str,
    *,
    resolver: Resolver = system_resolver,
    allowed_ports: frozenset[int] = frozenset({80, 443}),
) -> SafeUrl:
    """Return a normalized URL and its resolved public addresses, or raise UnsafeUrlError."""
    url = raw_url.strip()
    if not url:
        raise UnsafeUrlError("empty", "URL is empty.")
    if len(url) > MAX_URL_LENGTH:
        raise UnsafeUrlError("too_long", "URL is too long.")
    if any(ord(ch) < 0x20 or ch in " \\" for ch in url):
        raise UnsafeUrlError("invalid_characters", "URL contains spaces, backslashes, or control characters.")

    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise UnsafeUrlError("malformed", "URL could not be parsed.") from exc

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsafeUrlError("scheme_not_allowed", "Only http and https URLs are accepted.")
    if parts.username is not None or parts.password is not None:
        raise UnsafeUrlError("credentials_in_url", "URLs with embedded credentials are not accepted.")

    hostname = (parts.hostname or "").rstrip(".")
    if not hostname:
        raise UnsafeUrlError("missing_host", "URL has no host.")
    try:
        hostname = hostname.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise UnsafeUrlError("invalid_host", "Host name is not valid.") from exc

    if hostname == "localhost" or hostname.endswith(_BLOCKED_HOST_SUFFIXES):
        raise UnsafeUrlError("private_host", "Local and internal host names are not accepted.")
    try:
        ipaddress.ip_address(hostname.strip("[]"))
    except ValueError:
        pass
    else:
        raise UnsafeUrlError("ip_literal", "Use a host name, not an IP address.")

    effective_port = port if port is not None else DEFAULT_PORTS[scheme]
    if effective_port not in allowed_ports:
        raise UnsafeUrlError("port_not_allowed", "Only standard web ports are accepted.")

    try:
        addresses = tuple(resolver(hostname, effective_port))
    except (OSError, UnicodeError) as exc:
        raise UnsafeUrlError("dns_failure", "Host name could not be resolved.") from exc
    if not addresses:
        raise UnsafeUrlError("dns_failure", "Host name could not be resolved.")
    for address in addresses:
        try:
            public = _is_public(address)
        except ValueError as exc:
            raise UnsafeUrlError("dns_failure", "Resolver returned an invalid address.") from exc
        if not public:
            raise UnsafeUrlError("private_address", "URL resolves to a private or reserved network address.")

    netloc = hostname if port is None else f"{hostname}:{port}"
    normalized = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
    return SafeUrl(url=normalized, hostname=hostname, port=effective_port, addresses=addresses)
