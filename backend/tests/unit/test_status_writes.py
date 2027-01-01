"""Static guard: only ``apps/applications/transitions.py`` writes application, approval,
submission attempt or document statuses."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
ALLOWED = BACKEND / "apps" / "applications" / "transitions.py"
WRITERS = {"update", "create", "get_or_create", "update_or_create", "bulk_update", "bulk_create"}
MODELS = {"JobApplication", "ApplicationApproval", "ApplicationSubmissionAttempt", "ApplicationDocument"}
NAMES = re.compile(r"applic|approval|attempt|document", re.IGNORECASE)
NOT_THESE_MODELS = {"call_record"}  # an LLM usage record


def violations(source: str, *, inside_applications: bool) -> list[int]:
    """Lines that write a status. Inside the applications app every receiver counts."""
    tree = ast.parse(source)

    def relevant(node: ast.AST) -> bool:
        text = ast.unparse(node)
        if text.split(".")[0] in NOT_THESE_MODELS:
            return False
        return inside_applications or bool(NAMES.search(text))

    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for item in ast.walk(target):
                    if isinstance(item, ast.Attribute) and item.attr == "status" and relevant(item.value):
                        found.append(node.lineno)
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        writes_status = any(k.arg == "status" for k in node.keywords)
        if name in WRITERS and isinstance(func, ast.Attribute) and relevant(func.value):
            bulk = name == "bulk_update" and "'status'" in ast.unparse(node)
            if writes_status or bulk or "'status'" in "".join(ast.unparse(k) for k in node.keywords if k.arg is None):
                found.append(node.lineno)
        else:
            direct = name in MODELS and writes_status
            by_setattr = name == "setattr" and len(node.args) > 1 and ast.unparse(node.args[1]) == "'status'"
            if direct or (by_setattr and relevant(node.args[0])):
                found.append(node.lineno)
    return found


def test_only_the_transition_module_writes_statuses() -> None:
    bad = []
    for root in ("apps", "ai", "common", "connectors", "config"):
        for path in (BACKEND / root).rglob("*.py"):
            if path == ALLOWED or "migrations" in path.parts:
                continue
            source = path.read_text()
            inside = (BACKEND / "apps" / "applications") in path.parents
            if not inside and "apps.applications" not in source:
                continue
            bad += [f"{path.relative_to(BACKEND)}:{line}" for line in violations(source, inside_applications=inside)]
    assert not bad, bad


@pytest.mark.parametrize(
    "code",
    [
        "application.status = 'approved'",
        "a.status, b = 'used', 1",
        "JobApplication.objects.filter(pk=1).update(status='submitted')",
        "application.approvals.create(status='active')",
        "ApplicationApproval(status='active')",
        "setattr(approval, 'status', 'used')",
        "ApplicationSubmissionAttempt.objects.bulk_update(attempts, ['status'])",
    ],
)
def test_the_guard_detects_writes(code: str) -> None:
    assert violations(code, inside_applications=False) or violations(code, inside_applications=True)
