from __future__ import annotations

from collections.abc import Callable

import pytest

from common.security.url_safety import UnsafeUrlError, validate_public_url


def resolver_returning(*addresses: str) -> Callable[[str, int], list[str]]:
    def resolve(hostname: str, port: int) -> list[str]:
        return list(addresses)

    return resolve


PUBLIC = resolver_returning("93.184.215.14")


def test_accepts_public_https_url_and_normalizes() -> None:
    result = validate_public_url("  HTTPS://Jobs.Example.com/careers/123?gh_jid=9#apply ", resolver=PUBLIC)
    assert result.url == "https://jobs.example.com/careers/123?gh_jid=9"
    assert result.port == 443
    assert result.addresses == ("93.184.215.14",)


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("", "empty"),
        ("ftp://example.com/file", "scheme_not_allowed"),
        ("file:///etc/passwd", "scheme_not_allowed"),
        ("javascript:alert(1)", "scheme_not_allowed"),
        ("https://user:pass@example.com/", "credentials_in_url"),
        ("https://localhost/admin", "private_host"),
        ("https://api.internal/x", "private_host"),
        ("http://127.0.0.1/", "ip_literal"),
        ("http://[::1]/", "ip_literal"),
        ("https://example.com:8443/", "port_not_allowed"),
        ("https://example.com/a b", "invalid_characters"),
        ("https://example.com:99999/", "malformed"),
    ],
)
def test_rejects_unsafe_urls(url: str, code: str) -> None:
    with pytest.raises(UnsafeUrlError) as excinfo:
        validate_public_url(url, resolver=PUBLIC)
    assert excinfo.value.code == code


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.3.4",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # carrier-grade NAT
        "0.0.0.0",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "224.0.0.1",
    ],
)
def test_rejects_hosts_resolving_to_non_public_addresses(address: str) -> None:
    with pytest.raises(UnsafeUrlError) as excinfo:
        validate_public_url("https://rebind.example.com/", resolver=resolver_returning(address))
    assert excinfo.value.code == "private_address"


def test_rejects_when_any_resolved_address_is_private() -> None:
    with pytest.raises(UnsafeUrlError):
        validate_public_url("https://mixed.example.com/", resolver=resolver_returning("93.184.215.14", "10.0.0.1"))


def test_dns_failure_is_reported() -> None:
    def failing(hostname: str, port: int) -> list[str]:
        raise OSError("no such host")

    with pytest.raises(UnsafeUrlError) as excinfo:
        validate_public_url("https://missing.example.com/", resolver=failing)
    assert excinfo.value.code == "dns_failure"


def test_internationalized_host_is_idna_encoded() -> None:
    result = validate_public_url("https://bücher.example/jobs", resolver=PUBLIC)
    assert result.hostname == "xn--bcher-kva.example"
