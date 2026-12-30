import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  applyWorkflowEvent,
  applyWorkflowEvents,
  deriveProgress,
  deriveStageStatus,
  eventEffects,
  isWorkflowTerminal,
  progressPercent,
  type LiveWorkflowState,
} from "../../lib/workflow-state.ts";
import type { AgentTask } from "../../lib/types.ts";
import { event, report, task, workflow } from "./agent-fixtures.ts";

const start = (): LiveWorkflowState => ({ workflow: workflow(), lastSequence: 0 });
const stageOf = (state: LiveWorkflowState, key: string) =>
  state.workflow.stages.find((s) => s.key === key)?.status;
const taskOf = (state: LiveWorkflowState, id: string) => state.workflow.tasks.find((t) => t.id === id);

describe("workflow reducer", () => {
  it("applies task status changes and derives stage status and progress", () => {
    let state = applyWorkflowEvents(start(), [
      event(1, "task.status", { status: "running", attempt: 1 }, "t1"),
      event(2, "task.status", { status: "completed", summary: "Fetched 20 jobs", duration_ms: 1200 }, "t1"),
      event(3, "task.status", { status: "running", attempt: 1 }, "t2"),
    ]);
    assert.equal(taskOf(state, "t1")?.status, "completed");
    assert.equal(taskOf(state, "t1")?.summary, "Fetched 20 jobs");
    assert.equal(taskOf(state, "t1")?.duration_ms, 1200);
    assert.equal(taskOf(state, "t1")?.started_at, "2026-03-10T12:00:11Z", "started_at from the event time");
    assert.equal(stageOf(state, "searching_jobs"), "running");
    assert.deepEqual(state.workflow.progress, { completed: 1, total: 3 });
    assert.equal(state.lastSequence, 3);

    state = applyWorkflowEvent(state, event(4, "task.status", { status: "completed" }, "t2"));
    assert.equal(stageOf(state, "searching_jobs"), "completed");
    assert.equal(stageOf(state, "evaluating_matches"), "pending");
    assert.equal(stageOf(state, "later_phases"), "skipped", "stages without tasks keep the server status");
    assert.deepEqual(state.workflow.progress, { completed: 2, total: 3 });
  });

  it("approximates task timing from event times when the payload has none", () => {
    let state = applyWorkflowEvents(start(), [
      event(1, "task.status", { status: "running", attempt: 1 }, "t1"),
      event(4, "task.status", { status: "failed", attempt: 1 }, "t1"),
    ]);
    assert.equal(taskOf(state, "t1")?.completed_at, "2026-03-10T12:00:14Z");
    assert.equal(taskOf(state, "t1")?.duration_ms, 3000);
    state = applyWorkflowEvent(state, event(6, "task.status", { status: "running", attempt: 2 }, "t1"));
    assert.equal(taskOf(state, "t1")?.started_at, "2026-03-10T12:00:16Z");
    assert.equal(taskOf(state, "t1")?.completed_at, null);
    assert.equal(taskOf(state, "t1")?.duration_ms, null);
  });

  it("ignores duplicate and older events (idempotent by sequence)", () => {
    const once = applyWorkflowEvents(start(), [
      event(1, "task.status", { status: "running" }, "t1"),
      event(2, "task.status", { status: "completed" }, "t1"),
    ]);
    const again = applyWorkflowEvents(once, [
      event(1, "task.status", { status: "running" }, "t1"),
      event(2, "task.status", { status: "completed" }, "t1"),
    ]);
    assert.equal(again, once, "same object: nothing changed");
    const older = applyWorkflowEvent(once, event(1, "task.status", { status: "failed" }, "t1"));
    assert.equal(older, once);
    assert.equal(taskOf(older, "t1")?.status, "completed");
  });

  it("applies a batch in sequence order regardless of delivery order", () => {
    const shuffled = applyWorkflowEvents(start(), [
      event(2, "task.status", { status: "completed" }, "t1"),
      event(1, "task.status", { status: "running" }, "t1"),
    ]);
    assert.equal(taskOf(shuffled, "t1")?.status, "completed");
    assert.equal(shuffled.lastSequence, 2);
  });

  it("marks a stage failed and keeps the task error, then clears it on retry", () => {
    let state = applyWorkflowEvent(
      start(),
      event(
        1,
        "task.status",
        { status: "failed", error: { code: "timeout", message: "Source timed out", retryable: true } },
        "t1",
      ),
    );
    assert.equal(stageOf(state, "searching_jobs"), "failed");
    assert.deepEqual(taskOf(state, "t1")?.error, {
      code: "timeout",
      message: "Source timed out",
      retryable: true,
    });
    state = applyWorkflowEvent(state, event(2, "task.status", { status: "running", attempt: 2 }, "t1"));
    assert.equal(taskOf(state, "t1")?.error, null);
    assert.equal(taskOf(state, "t1")?.attempt, 2);
    assert.equal(stageOf(state, "searching_jobs"), "running");
  });

  it("uses stages and progress from the payload when the server sends them", () => {
    const sent = workflow().stages.map((s) =>
      s.key === "searching_jobs" ? { ...s, status: "completed" as const } : s,
    );
    const state = applyWorkflowEvent(
      start(),
      event(
        1,
        "task.status",
        { status: "running", stages: sent, progress: { completed: 5, total: 9 } },
        "t3",
      ),
    );
    assert.equal(stageOf(state, "searching_jobs"), "completed");
    assert.deepEqual(state.workflow.progress, { completed: 5, total: 9 });
  });

  it("adds a task that arrives as a full object and patches progress text", () => {
    const added = task("t4", { stage: "quality_checks", status: "running" });
    let state = applyWorkflowEvent(start(), event(1, "task.status", { task: added }, "t4"));
    assert.equal(state.workflow.tasks.length, 4);
    assert.equal(stageOf(state, "quality_checks"), "running");
    state = applyWorkflowEvent(state, event(2, "task.progress", { message: "Checked 10 of 25" }, "t4"));
    assert.equal(taskOf(state, "t4")?.summary, "Checked 10 of 25");
  });

  it("skips task events for unknown tasks but still advances the sequence", () => {
    const state = applyWorkflowEvent(start(), event(1, "task.status", { status: "running" }, "missing"));
    assert.deepEqual(state.workflow, start().workflow);
    assert.equal(state.lastSequence, 1);
  });

  it("applies workflow status, completion time and the report", () => {
    let state = applyWorkflowEvent(start(), event(1, "workflow.report", { report: report() }));
    assert.equal(state.workflow.report?.headline, "12 relevant backend roles");
    state = applyWorkflowEvent(state, event(2, "workflow.status", { status: "completed" }));
    assert.equal(state.workflow.status, "completed");
    assert.equal(state.workflow.completed_at, "2026-03-10T12:00:12Z");
    const bad = applyWorkflowEvent(state, event(3, "workflow.status", { status: "exploded" }));
    assert.equal(bad.workflow.status, "completed", "unknown statuses are ignored");
    const noReport = applyWorkflowEvent(start(), event(1, "workflow.report", { report: { headline: 3 } }));
    assert.equal(noReport.workflow.report, null, "malformed reports are ignored");
  });

  it("records a workflow error", () => {
    const state = applyWorkflowEvent(
      start(),
      event(1, "workflow.status", {
        status: "failed",
        error: { code: "provider_down", message: "AI unavailable" },
      }),
    );
    assert.deepEqual(state.workflow.error, { code: "provider_down", message: "AI unavailable" });
    assert.ok(isWorkflowTerminal(state.workflow.status));
  });
});

describe("workflow derivation helpers", () => {
  it("derives stage status from its tasks", () => {
    const t = (status: AgentTask["status"]) => task("x", { status });
    assert.equal(deriveStageStatus("pending", []), "pending");
    assert.equal(deriveStageStatus("skipped", []), "skipped");
    assert.equal(deriveStageStatus("pending", [t("completed"), t("retry_scheduled")]), "running");
    assert.equal(deriveStageStatus("pending", [t("completed"), t("failed")]), "failed");
    assert.equal(deriveStageStatus("pending", [t("skipped"), t("skipped")]), "skipped");
    assert.equal(deriveStageStatus("pending", [t("completed"), t("skipped")]), "completed");
    assert.equal(deriveStageStatus("pending", [t("completed"), t("pending")]), "running");
    assert.equal(deriveStageStatus("pending", [t("blocked")]), "pending");
  });

  it("keeps the server's progress unit", () => {
    const byTasks = workflow({
      tasks: [task("a", { status: "completed" }), task("b")],
      progress: { completed: 0, total: 2 },
    });
    assert.deepEqual(deriveProgress(byTasks), { completed: 1, total: 2 });
    // Nine stages since Phase 4 added customizing_resumes.
    const byStages = workflow({ progress: { completed: 0, total: 9 } });
    assert.deepEqual(
      deriveProgress(byStages),
      { completed: 3, total: 9 },
      "2 completed + later_phases skipped",
    );
    const other = workflow({ progress: { completed: 4, total: 11 } });
    assert.deepEqual(deriveProgress(other), { completed: 4, total: 11 });
  });

  it("computes the progress percentage", () => {
    assert.equal(progressPercent({ completed: 1, total: 3 }), 33);
    assert.equal(progressPercent({ completed: 5, total: 3 }), 100);
    assert.equal(progressPercent({ completed: 0, total: 0 }), null);
  });

  it("reports what a batch means for other cached data", () => {
    assert.deepEqual(eventEffects([event(1, "task.status")]), {
      refetchDetail: false,
      terminal: false,
      messages: false,
    });
    assert.deepEqual(eventEffects([event(1, "workflow.report"), event(2, "message")]), {
      refetchDetail: true,
      terminal: false,
      messages: true,
    });
    assert.deepEqual(eventEffects([event(1, "workflow.status", { status: "cancelled" })]), {
      refetchDetail: true,
      terminal: true,
      messages: false,
    });
    assert.equal(eventEffects([event(1, "workflow.status", { status: "running" })]).terminal, false);
  });
});
