from __future__ import annotations

import json
import logging

from apps.core.logging import JsonFormatter, RedactingFilter, redact, request_id_var


def test_redact_masks_sensitive_keys_and_tokens() -> None:
    data = {
        "password": "hunter2",
        "nested": {"api_key": "sk-123", "ok": "value"},
        "header": "Bearer abc.def.ghi",
        "jwt": "token eyJhbGciOi.eyJzdWIiOi.signature",
    }
    assert redact(data) == {
        "password": "[REDACTED]",
        "nested": {"api_key": "[REDACTED]", "ok": "value"},
        "header": "Bearer [REDACTED]",
        "jwt": "token [REDACTED_JWT]",
    }


def test_json_formatter_includes_request_id_and_redacts_extra() -> None:
    request_id_var.set("req-12345678")
    record = logging.makeLogRecord({"msg": "login with Bearer secret.token.value", "levelname": "INFO", "token": "x"})
    record.request_id = request_id_var.get()
    RedactingFilter().filter(record)
    payload = json.loads(JsonFormatter().format(record))
    assert payload["request_id"] == "req-12345678"
    assert "secret.token.value" not in payload["msg"]
    assert payload["extra"]["token"] == "[REDACTED]"
