"""Agent base class and the context the executor hands to ``run``."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ai.schemas.contracts import SearchIntent

from ..errors import AgentTimeout, TaskCancelled
from ..llm import CallRecord
from ..tools import ToolBox

PREVIEW_LIMIT = 2048


@dataclass
class AgentResult:
    output: dict[str, Any]
    summary: str
    events: list[dict[str, Any]] = field(default_factory=list)


class AgentContext:
    """Everything one task run may use. Data and side effects go through ``tools``."""

    def __init__(
        self,
        *,
        user: Any,
        workflow: Any,
        task: Any,
        tools: ToolBox,
        timeout_s: float,
        emit: Callable[[str, dict[str, Any]], None],
        is_cancel_requested: Callable[[], bool],
        load_outputs: Callable[[], dict[str, dict[str, Any]]],
    ) -> None:
        self.user = user
        self.workflow = workflow
        self.task = task
        self.tools = tools
        self.deadline = time.monotonic() + timeout_s
        self._emit = emit
        self._is_cancel_requested = is_cancel_requested
        self._load_outputs = load_outputs
        self._outputs: dict[str, dict[str, Any]] | None = None
        self.llm_records: list[CallRecord] = []

    @property
    def input(self) -> dict[str, Any]:
        return dict(self.task.input or {})

    @property
    def settings(self) -> dict[str, Any]:
        return dict(self.workflow.settings_snapshot or {})

    @property
    def intent(self) -> SearchIntent:
        return SearchIntent.from_dict(self.workflow.intent)

    def outputs(self) -> dict[str, dict[str, Any]]:
        """Outputs of the workflow's completed tasks, by task key."""
        if self._outputs is None:
            self._outputs = self._load_outputs()
        return self._outputs

    def output_of(self, key: str) -> dict[str, Any]:
        return self.outputs().get(key) or {}

    def checkpoint(self) -> None:
        """Called between steps: stop when the workflow was cancelled or the time limit passed."""
        if self._is_cancel_requested():
            raise TaskCancelled("The workflow was cancelled.")
        if time.monotonic() > self.deadline:
            raise AgentTimeout("This step took longer than its time limit.")

    def progress(self, message: str, **data: Any) -> None:
        self._emit("task.progress", {"message": message[:300], **data})


class Agent:
    name: ClassVar[str]
    title: ClassVar[str]
    description: ClassVar[str]
    kind: ClassVar[str] = "deterministic"  # deterministic | llm | hybrid
    permissions: ClassVar[frozenset[str]] = frozenset()
    timeout_s: ClassVar[int] = 60
    max_attempts: ClassVar[int] = 3
    phase: ClassVar[int] = 3
    input_schema: ClassVar[dict[str, Any]] = {"type": "object"}
    output_schema: ClassVar[dict[str, Any]] = {"type": "object"}

    def run(self, ctx: AgentContext) -> AgentResult:
        raise NotImplementedError

    def preview(self, output: dict[str, Any] | None) -> dict[str, Any] | None:
        """A small view of the output for the activity UI (at most 2 KB of JSON)."""
        if not output:
            return None
        preview: dict[str, Any] = {}
        for key, value in output.items():
            if isinstance(value, list):
                preview[f"{key}_count"] = len(value)
            elif isinstance(value, dict):
                preview[f"{key}_keys"] = sorted(value)[:10]
            elif isinstance(value, str):
                preview[key] = value[:200]
            else:
                preview[key] = value
            if len(json.dumps(preview, default=str)) > PREVIEW_LIMIT:
                preview.pop(next(reversed(preview)))
                break
        return preview


def catalog_entry(agent: Agent | type[Agent], *, enabled: bool) -> dict[str, Any]:
    return {
        "name": agent.name,
        "title": agent.title,
        "description": agent.description,
        "kind": agent.kind,
        "permissions": sorted(agent.permissions),
        "timeout_s": agent.timeout_s,
        "max_attempts": agent.max_attempts,
        "enabled": enabled,
        "phase": agent.phase,
    }
