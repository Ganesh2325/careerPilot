"""Validate JSON-like data against a subset of JSON Schema.

Supported keywords: ``type`` (a name or a list of names), ``properties``, ``required``, ``enum``,
``items``, ``minimum``, ``maximum``, ``minLength``, ``maxLength``, ``minItems``, ``maxItems``,
``additionalProperties: false``. ``title`` and ``description`` are ignored. Any other keyword is
rejected when the schema is checked, so a schema can never silently rely on an unsupported rule.

This replaces Pydantic (the design names Pydantic v2; the build environment cannot install new
packages). Errors carry a JSON path and the rule that failed, never the offending value, so they are
safe to log and to show to a model in a retry.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

SUPPORTED_KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "enum",
        "items",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "additionalProperties",
        "title",
        "description",
    }
)
_TYPES = frozenset({"string", "integer", "number", "boolean", "array", "object", "null"})


class SchemaError(ValueError):
    """The schema itself uses something this validator does not support."""


class ValidationFailed(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _type_ok(value: Any, name: str) -> bool:
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    return value is None  # "null"


def check_schema(schema: Mapping[str, Any], path: str = "$") -> None:
    """Raise SchemaError when the schema uses an unsupported keyword or type."""
    unknown = set(schema) - SUPPORTED_KEYWORDS
    if unknown:
        raise SchemaError(f"{path}: unsupported schema keywords {sorted(unknown)}")
    types = schema.get("type")
    names = [types] if isinstance(types, str) else list(types or [])
    if any(n not in _TYPES for n in names):
        raise SchemaError(f"{path}: unsupported type {types!r}")
    if "additionalProperties" in schema and schema["additionalProperties"] is not False:
        raise SchemaError(f"{path}: only additionalProperties: false is supported")
    for key, sub in (schema.get("properties") or {}).items():
        check_schema(sub, f"{path}.{key}")
    if isinstance(schema.get("items"), Mapping):
        check_schema(schema["items"], f"{path}[]")


def validate(value: Any, schema: Mapping[str, Any], path: str = "$") -> list[str]:
    """Return a list of errors; empty when the value is valid."""
    errors: list[str] = []
    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else list(types)
        if not any(_type_ok(value, n) for n in names):
            return [f"{path}: expected {'|'.join(names)}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: not one of the allowed values")
    if isinstance(value, str):
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']} characters")
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']} characters")
    if isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum {schema['maximum']}")
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        items = schema.get("items")
        if isinstance(items, Mapping):
            for i, item in enumerate(value):
                errors.extend(validate(item, items, f"{path}[{i}]"))
    if isinstance(value, dict):
        props: Mapping[str, Any] = schema.get("properties") or {}
        for key in schema.get("required") or ():
            if key not in value:
                errors.append(f"{path}.{key}: required")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}: unexpected property {str(key)[:40]!r}")
        for key, sub in props.items():
            if key in value:
                errors.extend(validate(value[key], sub, f"{path}.{key}"))
    return errors


def ensure_valid(value: Any, schema: Mapping[str, Any]) -> None:
    errors = validate(value, schema)
    if errors:
        raise ValidationFailed(errors)


def provider_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """A copy for an LLM provider's structured-output field.

    String-length limits are removed (providers support them unevenly); our own validator still
    enforces them on the response. Everything else in the supported subset is kept.
    """
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in {"maxLength", "minLength"}:
            continue
        if key == "properties":
            out[key] = {k: provider_schema(v) for k, v in value.items()}
        elif key == "items" and isinstance(value, Mapping):
            out[key] = provider_schema(value)
        elif isinstance(value, list):
            out[key] = list(value)
        else:
            out[key] = value
    return out
