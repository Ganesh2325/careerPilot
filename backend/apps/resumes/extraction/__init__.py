"""Deterministic resume extraction: the first stage of the Resume Intelligence Agent.

Pipeline: validate file -> extract text -> extract profile. Every output item is an
unverified claim with a source span; nothing is inferred beyond the text.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .file_validation import DetectedFile, FileValidationError, detect_resume_file
from .profile_extractor import EXTRACTOR_VERSION, extract_profile
from .text_extraction import ExtractedText, ExtractionError, extract_text
from .types import ExtractedProfile

__all__ = [
    "EXTRACTOR_VERSION",
    "DetectedFile",
    "ExtractedProfile",
    "ExtractedText",
    "ExtractionError",
    "FileValidationError",
    "ResumeExtractionResult",
    "process_resume",
]


@dataclass(frozen=True)
class ResumeExtractionResult:
    file: DetectedFile
    text: ExtractedText
    profile: ExtractedProfile


def process_resume(data: bytes, filename: str, *, today: date | None = None) -> ResumeExtractionResult:
    """Run the full pipeline. Raises FileValidationError or ExtractionError with a stable ``code``."""
    detected = detect_resume_file(data, filename)
    text = extract_text(data, detected.kind)
    profile = extract_profile(text.text, document_links=text.links, today=today)
    return ResumeExtractionResult(file=detected, text=text, profile=profile)
