"""Resume tailoring core (framework-free): master document, job keywords, deterministic tailoring,
the rephrase validator, and the quality gates. The Django service is ``apps/resumes/generation.py``."""

from __future__ import annotations

from .gates import GATES, GateInput, run_gates
from .keywords import JobKeywords, extract_job_keywords, keyword_coverage, verified_skill_universe
from .master import Fact, Master, build_master
from .rephrase import apply_rewrites, prompt_data, select_bullets, validate_rewrite
from .tailor import Change, TailoringResult, apply_changes, plan_tailoring

__all__ = [
    "GATES",
    "Change",
    "Fact",
    "GateInput",
    "JobKeywords",
    "Master",
    "TailoringResult",
    "apply_changes",
    "apply_rewrites",
    "build_master",
    "extract_job_keywords",
    "keyword_coverage",
    "plan_tailoring",
    "prompt_data",
    "run_gates",
    "select_bullets",
    "validate_rewrite",
    "verified_skill_universe",
]
