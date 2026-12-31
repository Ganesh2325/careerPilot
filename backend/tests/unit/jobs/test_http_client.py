from __future__ import annotations

import pytest

from connectors.http import HttpClientError, HttpResponse, SafeHttpClient
from tests.helpers.http import FakeTransport, fake_resolver, json_response, redirect

API = "https://api.example.com/data"


def _client(transport: FakeTransport, **kwargs: object) -> SafeHttpClient:
    return SafeHttpClient(transport=transport, resolver=fake_resolver({"internal.example.com": ["10.0.0.5"]}), **kwargs)  # type: ignore[arg-type]


def test_get_json_sends_descriptive_user_agent_and_pins_resolved_address() -> None:
    transport = FakeTransport({API: json_response(API, {"ok": True})})
    assert _client(transport).get_json(API) == {"ok": True}
    request = transport.requests[0]
    assert request.headers["User-Agent"].startswith("CareerPilotBot/0.1 (+")
    assert request.addresses == ("93.184.216.34",)
    assert request.timeout == 15.0
    assert request.max_bytes == 15 * 1024 * 1024


def test_redirect_to_private_address_is_refused_before_connecting() -> None:
    transport = FakeTransport({API: redirect(API, "https://internal.example.com/admin")})
    with pytest.raises(HttpClientError) as exc:
        _client(transport).get(API)
    assert exc.value.code == "unsafe_url"
    assert transport.urls == [API]  # the private host was never requested


@pytest.mark.parametrize(
    "location",
    ["http://169.254.169.254/latest/meta-data/", "https://localhost/", "https://127.0.0.1/", "file:///etc/passwd"],
)
def test_redirects_to_internal_targets_are_refused(location: str) -> None:
    transport = FakeTransport({API: redirect(API, location)})
    with pytest.raises(HttpClientError) as exc:
        _client(transport, require_https=False).get(API)
    assert exc.value.code == "unsafe_url"
    assert len(transport.requests) == 1


def test_relative_redirect_is_followed_and_revalidated() -> None:
    final = "https://api.example.com/v2/data"
    transport = FakeTransport({API: redirect(API, "/v2/data", 301), final: json_response(final, [1])})
    assert _client(transport).get_json(API) == [1]
    assert transport.urls == [API, final]


def test_redirect_limit() -> None:
    urls = [f"https://api.example.com/{i}" for i in range(6)]
    transport = FakeTransport({urls[i]: redirect(urls[i], urls[i + 1]) for i in range(5)})
    with pytest.raises(HttpClientError) as exc:
        _client(transport).get(urls[0])
    assert exc.value.code == "too_many_redirects"
    assert len(transport.requests) == 4  # the first request plus three redirects


def test_https_required_by_default_including_redirect_downgrades() -> None:
    transport = FakeTransport({API: redirect(API, "http://api.example.com/data")})
    with pytest.raises(HttpClientError) as exc:
        _client(transport).get(API)
    assert exc.value.code == "https_required"
    with pytest.raises(HttpClientError):
        _client(FakeTransport()).get("http://api.example.com/data")


def test_initial_private_url_is_refused() -> None:
    transport = FakeTransport()
    with pytest.raises(HttpClientError) as exc:
        _client(transport).get("https://internal.example.com/")
    assert exc.value.code == "unsafe_url"
    assert transport.requests == []


def test_oversized_response_is_rejected() -> None:
    transport = FakeTransport({API: HttpResponse(status=200, url=API, body=b"x" * 101)})
    with pytest.raises(HttpClientError) as exc:
        _client(transport, max_bytes=100).get(API)
    assert exc.value.code == "response_too_large"


def test_http_errors_and_bad_json_are_classified() -> None:
    transport = FakeTransport(
        {
            API: HttpResponse(status=503, url=API),
            "https://api.example.com/bad": HttpResponse(status=200, url="https://api.example.com/bad", body=b"{nope"),
        }
    )
    with pytest.raises(HttpClientError) as exc:
        _client(transport).get_json(API)
    assert (exc.value.code, exc.value.status, exc.value.retryable) == ("http_error", 503, True)
    with pytest.raises(HttpClientError) as exc:
        _client(transport).get_json("https://api.example.com/bad")
    assert exc.value.code == "invalid_json"
