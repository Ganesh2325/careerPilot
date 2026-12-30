"""Payload schemas per fact type, plus conversion from extraction output to fact payloads."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from django.core.validators import URLValidator
from rest_framework import serializers

from .models import FactType

PARTIAL_DATE = r"^\d{4}(-(0[1-9]|1[0-2]))?$"


def _text(max_length: int = 300, **kwargs: Any) -> serializers.CharField:
    return serializers.CharField(max_length=max_length, **kwargs)


def _optional(max_length: int = 300) -> serializers.CharField:
    return serializers.CharField(max_length=max_length, required=False, allow_blank=True, allow_null=True, default=None)


def _date() -> serializers.RegexField:
    return serializers.RegexField(PARTIAL_DATE, required=False, allow_null=True, default=None)


def _list(max_items: int = 30, max_length: int = 600) -> serializers.ListField:
    return serializers.ListField(
        child=serializers.CharField(max_length=max_length), max_length=max_items, required=False, default=list
    )


_http_url = URLValidator(schemes=["http", "https"])


def _url(required: bool = True) -> serializers.CharField:
    if required:
        return serializers.CharField(max_length=500, validators=[_http_url])
    return serializers.CharField(max_length=500, validators=[_http_url], required=False, allow_null=True, default=None)


class ValuePayload(serializers.Serializer):
    value = _text(200)


class EmailPayload(serializers.Serializer):
    value = serializers.EmailField(max_length=254)


class LinkPayload(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["linkedin", "github", "portfolio", "other"])
    url = _url()


class TextPayload(serializers.Serializer):
    text = _text(2000)


class SkillPayload(serializers.Serializer):
    name = _text(80)
    category = _text(40, required=False, default="uncategorized")


class ExperiencePayload(serializers.Serializer):
    title = _optional(150)
    organization = _optional(150)
    location = _optional(120)
    start = _date()
    end = _date()
    is_current = serializers.BooleanField(default=False)
    is_internship = serializers.BooleanField(default=False)
    bullets = _list()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs.get("title") and not attrs.get("organization"):
            raise serializers.ValidationError("A title or organization is required.")
        if attrs.get("is_current"):
            attrs["end"] = None
        start, end = attrs.get("start"), attrs.get("end")
        if start and end and end < start[: len(end)]:
            raise serializers.ValidationError("End date is before start date.")
        return attrs


class ProjectPayload(serializers.Serializer):
    name = _text(150)
    technologies = _list(30, 80)
    bullets = _list()
    url = _url(required=False)
    start = _date()
    end = _date()


class EducationPayload(serializers.Serializer):
    institution = _optional(200)
    degree = _optional(200)
    start = _date()
    end = _date()
    grade = _optional(60)
    details = _list(10, 300)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs.get("institution") and not attrs.get("degree"):
            raise serializers.ValidationError("An institution or degree is required.")
        return attrs


class CertificationPayload(serializers.Serializer):
    name = _text(200)
    issuer = _optional(150)
    date = _date()


PAYLOAD_SERIALIZERS: dict[str, type[serializers.Serializer]] = {
    FactType.CONTACT_NAME: ValuePayload,
    FactType.CONTACT_EMAIL: EmailPayload,
    FactType.CONTACT_PHONE: ValuePayload,
    FactType.LINK: LinkPayload,
    FactType.SUMMARY: TextPayload,
    FactType.SKILL: SkillPayload,
    FactType.EXPERIENCE: ExperiencePayload,
    FactType.PROJECT: ProjectPayload,
    FactType.EDUCATION: EducationPayload,
    FactType.CERTIFICATION: CertificationPayload,
    FactType.ACHIEVEMENT: TextPayload,
}


def validate_payload(fact_type: str, payload: Any) -> dict[str, Any]:
    serializer = PAYLOAD_SERIALIZERS[fact_type](data=payload)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


def fingerprint(fact_type: str, payload: dict[str, Any]) -> str:
    """Stable identity for deduplication: type + payload with case and whitespace normalized."""

    def norm(value: Any) -> Any:
        if isinstance(value, str):
            return " ".join(value.lower().split())
        if isinstance(value, list):
            return [norm(v) for v in value]
        if isinstance(value, dict):
            return {k: norm(v) for k, v in sorted(value.items())}
        return value

    identity = {"type": fact_type, "payload": norm(payload)}
    if fact_type == FactType.SKILL:  # one fact per skill name, whatever the category
        identity = {"type": fact_type, "name": norm(payload.get("name"))}
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


# --------------------------------------------------------------------------- extraction -> facts


def _iso(date: dict[str, Any] | None) -> str | None:
    if not date:
        return None
    return f"{date['year']:04d}-{date['month']:02d}" if date.get("month") else f"{date['year']:04d}"


def _range(dates: dict[str, Any] | None) -> dict[str, Any]:
    if not dates:
        return {"start": None, "end": None, "is_current": False}
    return {"start": _iso(dates.get("start")), "end": _iso(dates.get("end")), "is_current": bool(dates["is_current"])}


def facts_from_extraction(profile: dict[str, Any]) -> list[tuple[str, dict[str, Any], Any, list[Any]]]:
    """Return (fact_type, payload, source_span, issues) tuples from ExtractedProfile.to_dict() output."""
    out: list[tuple[str, dict[str, Any], Any, list[Any]]] = []
    contact = profile["contact"]
    for key, fact_type in (
        ("full_name", FactType.CONTACT_NAME),
        ("email", FactType.CONTACT_EMAIL),
        ("phone", FactType.CONTACT_PHONE),
    ):
        if contact.get(key):
            out.append((fact_type, {"value": contact[key]["value"]}, contact[key]["source"], []))
    for link in contact.get("links", []):
        out.append((FactType.LINK, {"kind": link["kind"], "url": link["url"]}, link["source"], []))
    if profile.get("summary"):
        out.append((FactType.SUMMARY, {"text": profile["summary"]["text"]}, profile["summary"]["source"], []))
    for skill in profile.get("skills", []):
        out.append((FactType.SKILL, {"name": skill["name"], "category": skill["category"]}, skill["sources"][0], []))
    for exp in profile.get("experience", []):
        payload = {
            "title": exp["title"],
            "organization": exp["organization"],
            "location": exp["location"],
            **_range(exp["dates"]),
            "is_internship": exp["is_internship"],
            "bullets": exp["bullets"],
        }
        out.append((FactType.EXPERIENCE, payload, exp["source"], exp["issues"]))
    for project in profile.get("projects", []):
        dates = _range(project["dates"])
        payload = {
            "name": project["name"],
            "technologies": project["technologies"],
            "bullets": project["bullets"],
            "url": project["url"],
            "start": dates["start"],
            "end": dates["end"],
        }
        out.append((FactType.PROJECT, payload, project["source"], project["issues"]))
    for edu in profile.get("education", []):
        dates = _range(edu["dates"])
        payload = {
            "institution": edu["institution"],
            "degree": edu["degree"],
            "start": dates["start"],
            "end": dates["end"],
            "grade": edu["grade"],
            "details": edu["details"],
        }
        out.append((FactType.EDUCATION, payload, edu["source"], edu["issues"]))
    for cert in profile.get("certifications", []):
        payload = {"name": cert["name"], "issuer": cert["issuer"], "date": _iso(cert["date"])}
        out.append((FactType.CERTIFICATION, payload, cert["source"], []))
    for item in profile.get("achievements", []):
        out.append((FactType.ACHIEVEMENT, {"text": item["text"]}, item["source"], []))
    return out
