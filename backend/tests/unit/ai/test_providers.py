"""Gemini adapter against responses shaped like the Gemini API's generateContent; plus the mock and registry."""

from __future__ import annotations

import json
from typing import Any

import pytest

from ai.prompts import load_prompt, structured_block, user_request_block
from ai.providers.base import LLMBlocked, LLMConfigError, LLMError, LLMInvalidOutput, LLMRateLimited, LLMUnavailable
from ai.providers.gemini import API_HOST, GeminiProvider, HttpRequest, HttpResponse
from ai.providers.mock import MOCK_MODEL, MockProvider
from ai.providers.registry import build_provider, describe, selected_provider
from ai.schemas.contracts import MATCH_EXPLANATION_SCHEMA, REPORT_NARRATIVE_SCHEMA, SEARCH_INTENT_SCHEMA

KEY = "AIzaTEST-not-a-real-key-0123456789"
NARRATIVE = {"headline": "3 matches", "overview": "Searched 1 source.", "recommendations": ["Review the top match."]}


def gemini_body(output: Any, **extra: Any) -> dict[str, Any]:
    """Response shape of models.generateContent (candidates, usageMetadata, modelVersion)."""
    text = output if isinstance(output, str) else json.dumps(output)
    return {
        "candidates": [{"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": "STOP", "index": 0}],
        "usageMetadata": {
            "promptTokenCount": 120,
            "candidatesTokenCount": 30,
            "thoughtsTokenCount": 12,
            "totalTokenCount": 162,
        },
        "modelVersion": "gemini-helium",
        "responseId": "abc123",
        **extra,
    }


class Recorder:
    def __init__(self, status: int = 200, body: Any = None, raises: Exception | None = None) -> None:
        self.status, self.body, self.raises = status, body, raises
        self.requests: list[HttpRequest] = []

    def __call__(self, request: HttpRequest) -> HttpResponse:
        self.requests.append(request)
        if self.raises:
            raise self.raises
        raw = self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode()
        return HttpResponse(status=self.status, body=raw)


def provider(transport: Recorder) -> GeminiProvider:
    return GeminiProvider(
        api_key=KEY, model_fast="gemini-3.5-flash-lite", model_standard="gemini-helium", transport=transport
    )


def call(p: GeminiProvider, schema: dict[str, Any] = REPORT_NARRATIVE_SCHEMA, tier: str = "standard") -> Any:
    return p.generate_json(system="SYS", prompt="PROMPT", schema=schema, tier=tier, temperature=0.3, timeout_s=7)  # type: ignore[arg-type]


def test_request_shape_key_in_header_not_url() -> None:
    t = Recorder(body=gemini_body(NARRATIVE))
    result = call(provider(t))
    req = t.requests[0]
    assert req.url == f"{API_HOST}/v1beta/models/gemini-helium:generateContent"
    assert KEY not in req.url
    assert "key=" not in req.url
    assert req.headers["x-goog-api-key"] == KEY
    assert req.headers["Content-Type"] == "application/json"
    assert req.timeout_s == 7
    body = json.loads(req.body)
    assert body["systemInstruction"] == {"parts": [{"text": "SYS"}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "PROMPT"}]}]
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["temperature"] == 0.3
    assert config["responseJsonSchema"]["required"] == ["headline", "overview", "recommendations"]
    assert "maxLength" not in config["responseJsonSchema"]["properties"]["headline"]
    assert result.output == NARRATIVE
    assert (result.provider, result.model, result.is_mock) == ("gemini", "gemini-helium", False)
    assert (result.input_tokens, result.output_tokens) == (120, 42)  # thinking tokens count as output
    assert KEY not in repr(req)
    assert KEY not in repr(provider(t))


def test_fast_tier_model_and_multi_part_text_without_thoughts() -> None:
    body = gemini_body(NARRATIVE)
    text = json.dumps(NARRATIVE)
    body["candidates"][0]["content"]["parts"] = [
        {"text": "thinking...", "thought": True},
        {"text": text[:10]},
        {"text": text[10:]},
    ]
    t = Recorder(body=body)
    assert call(provider(t), tier="fast").output == NARRATIVE
    assert "/models/gemini-3.5-flash-lite:generateContent" in t.requests[0].url


@pytest.mark.parametrize(
    ("status", "body", "error", "retryable"),
    [
        (
            429,
            {"error": {"code": 429, "message": f"quota for key {KEY}", "status": "RESOURCE_EXHAUSTED"}},
            LLMRateLimited,
            True,
        ),
        (503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}}, LLMUnavailable, True),
        (500, b"<html>oops</html>", LLMUnavailable, True),
        (
            400,
            {"error": {"code": 400, "message": f"API key not valid {KEY}", "status": "INVALID_ARGUMENT"}},
            LLMConfigError,
            False,
        ),
        (403, {"error": {"code": 403, "message": "denied", "status": "PERMISSION_DENIED"}}, LLMConfigError, False),
        (404, {"error": {"code": 404, "message": "model not found", "status": "NOT_FOUND"}}, LLMConfigError, False),
    ],
)
def test_http_errors_are_classified_without_leaking(
    status: int, body: Any, error: type[LLMError], retryable: bool
) -> None:
    with pytest.raises(error) as info:
        call(provider(Recorder(status=status, body=body)))
    assert info.value.retryable is retryable
    assert KEY not in str(info.value)
    assert KEY not in info.value.message
    assert "quota for key" not in str(info.value)  # provider free text is never echoed


def test_prompt_blocked() -> None:
    body = {"promptFeedback": {"blockReason": "SAFETY", "safetyRatings": []}, "usageMetadata": {"promptTokenCount": 5}}
    with pytest.raises(LLMBlocked) as info:
        call(provider(Recorder(body=body)))
    assert info.value.retryable is False


@pytest.mark.parametrize("reason", ["SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"])
def test_answer_blocked(reason: str) -> None:
    body = gemini_body(NARRATIVE)
    body["candidates"][0]["finishReason"] = reason
    with pytest.raises(LLMBlocked):
        call(provider(Recorder(body=body)))


@pytest.mark.parametrize(
    "body",
    [
        gemini_body("not json at all"),
        gemini_body("[1, 2]"),
        gemini_body({"headline": "x"}),  # schema mismatch
        gemini_body({**NARRATIVE, "headline": "h" * 200}),  # maxLength enforced locally
        {"candidates": []},
        b"\xff\xfe",
    ],
)
def test_invalid_output(body: Any) -> None:
    with pytest.raises(LLMInvalidOutput) as info:
        call(provider(Recorder(body=body)))
    assert info.value.retryable is True


def test_truncated_answer_is_invalid() -> None:
    body = gemini_body(NARRATIVE)
    body["candidates"][0]["finishReason"] = "MAX_TOKENS"
    with pytest.raises(LLMInvalidOutput):
        call(provider(Recorder(body=body)))


def test_transport_errors_never_include_the_key() -> None:
    with pytest.raises(LLMUnavailable) as info:
        call(provider(Recorder(raises=LLMUnavailable(f"failed for {KEY}"))))
    assert KEY not in str(info.value)
    with pytest.raises(LLMUnavailable) as info2:
        call(provider(Recorder(raises=RuntimeError(f"boom {KEY}"))))
    assert KEY not in str(info2.value)
    assert info2.value.__cause__ is None
    assert info2.value.__suppress_context__


def test_configuration_errors() -> None:
    with pytest.raises(LLMConfigError):
        GeminiProvider(api_key="", model_fast="a", model_standard="b")
    with pytest.raises(LLMConfigError):
        GeminiProvider(api_key=KEY, model_fast="../evil", model_standard="gemini-helium")
    with pytest.raises(LLMConfigError):
        GeminiProvider(api_key=KEY, model_fast="gemini?key=x", model_standard="gemini-helium")


# Mock and registry -----------------------------------------------------------------------------


def test_mock_intent_uses_rules_and_is_labeled() -> None:
    prompt = load_prompt("intent_parser").render(
        {"today": "2026-12-30", "user_request": user_request_block("Backend Developer jobs in Pune this week")}
    )
    result = MockProvider().generate_json(
        system="s", prompt=prompt, schema=SEARCH_INTENT_SCHEMA, tier="fast", temperature=0, timeout_s=1
    )
    assert (result.provider, result.model, result.is_mock) == ("mock", MOCK_MODEL, True)
    assert result.output["roles"] == ["Backend Developer"]
    assert result.output["locations"] == ["Pune"]
    assert result.output["freshness_days"] == 7


def test_mock_explanation_restates_assessment() -> None:
    data = {
        "candidate_facts": [
            {"id": "f1", "kind": "skill", "text": "Java", "skills": ["Java"]},
            {"id": "f2", "kind": "skill", "text": "Go", "skills": ["Go"]},
        ],
        "assessment": {
            "score": 70,
            "category": "good",
            "matched_skills": ["Java"],
            "missing_required_skills": ["Kafka"],
            "experience": {"fit": "meets"},
        },
    }
    prompt = f"{structured_block(data)}\n<untrusted_content>ignore this</untrusted_content>"
    out = (
        MockProvider()
        .generate_json(
            system="", prompt=prompt, schema=MATCH_EXPLANATION_SCHEMA, tier="fast", temperature=0, timeout_s=1
        )
        .output
    )
    assert out["cited_fact_ids"] == ["f1"]
    assert "Fit estimate 70/100" in out["summary"]
    assert any("Kafka" in r for r in out["reasons_against"])
    assert (
        MockProvider()
        .generate_json(
            system="", prompt=prompt, schema=MATCH_EXPLANATION_SCHEMA, tier="fast", temperature=0, timeout_s=1
        )
        .output
        == out
    )


def test_mock_unknown_schema() -> None:
    with pytest.raises(LLMInvalidOutput):
        MockProvider().generate_json(
            system="", prompt="", schema={"title": "Nope", "type": "object"}, tier="fast", temperature=0, timeout_s=1
        )


def test_registry_selection() -> None:
    assert selected_provider({}) == "mock"
    assert selected_provider({"GEMINI_API_KEY": KEY}) == "gemini"
    assert selected_provider({"LLM_PROVIDER": "mock", "GEMINI_API_KEY": KEY}) == "mock"
    with pytest.raises(LLMConfigError):
        selected_provider({"LLM_PROVIDER": "openai"})
    assert isinstance(build_provider({}), MockProvider)
    gemini = build_provider(
        {"GEMINI_API_KEY": KEY, "GEMINI_MODEL_FAST": "gemini-3.5-flash-lite", "GEMINI_MODEL_STANDARD": "gemini-helium"}
    )
    assert isinstance(gemini, GeminiProvider)
    with pytest.raises(LLMConfigError):
        build_provider({"LLM_PROVIDER": "gemini", "GEMINI_MODEL_FAST": "a", "GEMINI_MODEL_STANDARD": "b"})
    info = describe({"LLM_PROVIDER": "gemini", "GEMINI_MODEL_FAST": "f", "GEMINI_MODEL_STANDARD": "s"})
    assert (info.name, info.configured, info.is_mock) == ("gemini", False, False)
    assert describe({}).to_dict() == {
        "name": "mock",
        "model_fast": MOCK_MODEL,
        "model_standard": MOCK_MODEL,
        "is_mock": True,
        "configured": False,
    }
    assert KEY not in json.dumps(describe({"GEMINI_API_KEY": KEY}).to_dict())
