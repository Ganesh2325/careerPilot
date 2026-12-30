// Applies live workflow events to a WorkflowDetail snapshot. Pure and idempotent: an event whose
// sequence is not newer than the last applied one is ignored, so duplicates from a reconnect,
// a replay from sequence 0, or out-of-order delivery never change the result.
import {
  STAGE_STATUSES,
  TASK_STATUSES,
  WORKFLOW_STATUSES,
  type AgentTask,
  type StageStatus,
  type TaskStatus,
  type WorkflowDetail,
  type WorkflowEvent,
  type WorkflowReport,
  type WorkflowStage,
  type WorkflowStatus,
} from "./types.ts";

export interface LiveWorkflowState {
  workflow: WorkflowDetail;
  /** Highest event sequence applied so far (0 = none). */
  lastSequence: number;
}

const TERMINAL_WORKFLOW: ReadonlySet<WorkflowStatus> = new Set([
  "completed",
  "completed_with_errors",
  "failed",
  "cancelled",
]);

export function isWorkflowTerminal(status: WorkflowStatus | null | undefined): boolean {
  return status ? TERMINAL_WORKFLOW.has(status) : false;
}

const ACTIVE_TASK: ReadonlySet<TaskStatus> = new Set(["running", "retry_scheduled"]);
const DONE_TASK: ReadonlySet<TaskStatus> = new Set(["completed", "skipped"]);
const FINISHED_TASK: ReadonlySet<TaskStatus> = new Set(["completed", "skipped", "failed", "cancelled"]);

export function isTaskActive(status: TaskStatus): boolean {
  return ACTIVE_TASK.has(status);
}

// ----------------------------------------------------------------------------- payload narrowing

type Payload = Record<string, unknown>;

function isRecord(value: unknown): value is Payload {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T | undefined {
  return typeof value === "string" && (allowed as readonly string[]).includes(value)
    ? (value as T)
    : undefined;
}

const str = (value: unknown): string | undefined => (typeof value === "string" ? value : undefined);
const num = (value: unknown): number | undefined =>
  typeof value === "number" && Number.isFinite(value) ? value : undefined;
/** undefined = field absent (keep), null = explicitly cleared. */
const strOrNull = (value: unknown): string | null | undefined =>
  value === null ? null : typeof value === "string" ? value : undefined;
const numOrNull = (value: unknown): number | null | undefined => (value === null ? null : num(value));

function stagesFrom(value: unknown): WorkflowStage[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const stages: WorkflowStage[] = [];
  for (const item of value) {
    if (!isRecord(item)) return undefined;
    const key = str(item.key);
    const status = oneOf(item.status, STAGE_STATUSES);
    if (!key || !status) return undefined;
    stages.push({ key, label: str(item.label) ?? key, status });
  }
  return stages;
}

function progressFrom(value: unknown): WorkflowDetail["progress"] | undefined {
  if (!isRecord(value)) return undefined;
  const completed = num(value.completed);
  const total = num(value.total);
  return completed !== undefined && total !== undefined ? { completed, total } : undefined;
}

function isTask(value: unknown): value is AgentTask {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.key === "string" &&
    typeof value.stage === "string" &&
    oneOf(value.status, TASK_STATUSES) !== undefined &&
    Array.isArray(value.depends_on)
  );
}

function isReport(value: unknown): value is WorkflowReport {
  return (
    isRecord(value) &&
    typeof value.headline === "string" &&
    Array.isArray(value.top_matches) &&
    isRecord(value.stats) &&
    isRecord(value.qa)
  );
}

function taskErrorFrom(value: unknown): AgentTask["error"] | undefined {
  if (value === null) return null;
  if (!isRecord(value)) return undefined;
  const code = str(value.code);
  const message = str(value.message);
  if (code === undefined || message === undefined) return undefined;
  return { code, message, retryable: value.retryable === true };
}

function llmFrom(value: unknown): AgentTask["llm"] | undefined {
  if (value === null) return null;
  if (!isRecord(value)) return undefined;
  const provider = str(value.provider);
  const model = str(value.model);
  if (provider === undefined || model === undefined) return undefined;
  return {
    provider,
    model,
    is_mock: value.is_mock === true,
    input_tokens: num(value.input_tokens) ?? 0,
    output_tokens: num(value.output_tokens) ?? 0,
  };
}

// ----------------------------------------------------------------------------- derivation

/**
 * Stage status from the stage's tasks. Stages without tasks (for example `later_phases`, or
 * steps the orchestrator runs itself) keep the status the server sent.
 */
export function deriveStageStatus(current: StageStatus, tasks: readonly AgentTask[]): StageStatus {
  if (tasks.length === 0) return current;
  const statuses = tasks.map((t) => t.status);
  if (statuses.some((s) => ACTIVE_TASK.has(s))) return "running";
  if (statuses.includes("failed")) return "failed";
  if (statuses.every((s) => s === "skipped")) return "skipped";
  if (statuses.every((s) => DONE_TASK.has(s))) return "completed";
  if (statuses.includes("cancelled")) return current;
  if (statuses.some((s) => DONE_TASK.has(s))) return "running";
  return "pending";
}

export function deriveStages(stages: readonly WorkflowStage[], tasks: readonly AgentTask[]): WorkflowStage[] {
  return stages.map((stage) => {
    const status = deriveStageStatus(
      stage.status,
      tasks.filter((t) => t.stage === stage.key),
    );
    return status === stage.status ? stage : { ...stage, status };
  });
}

/**
 * Progress keeps the server's unit. When the server counts tasks (total equals the task count),
 * completed = completed or skipped tasks; when it counts stages, completed or skipped stages.
 * Otherwise the last server value is kept.
 */
export function deriveProgress(workflow: WorkflowDetail): WorkflowDetail["progress"] {
  const { total } = workflow.progress;
  if (workflow.tasks.length > 0 && total === workflow.tasks.length) {
    return { total, completed: workflow.tasks.filter((t) => DONE_TASK.has(t.status)).length };
  }
  if (workflow.stages.length > 0 && total === workflow.stages.length) {
    return {
      total,
      completed: workflow.stages.filter((s) => s.status === "completed" || s.status === "skipped").length,
    };
  }
  return workflow.progress;
}

function sameProgress(a: WorkflowDetail["progress"], b: WorkflowDetail["progress"]): boolean {
  return a.completed === b.completed && a.total === b.total;
}

// ----------------------------------------------------------------------------- event application

function patchTask(task: AgentTask, payload: Payload, event: WorkflowEvent): AgentTask {
  const next: AgentTask = { ...task };
  const status = oneOf(payload.status, TASK_STATUSES);
  if (status) next.status = status;
  const attempt = num(payload.attempt);
  if (attempt !== undefined) next.attempt = attempt;
  const maxAttempts = num(payload.max_attempts);
  if (maxAttempts !== undefined) next.max_attempts = maxAttempts;
  const summary = str(payload.summary);
  if (summary !== undefined) next.summary = summary;
  const duration = numOrNull(payload.duration_ms);
  if (duration !== undefined) next.duration_ms = duration;
  // Task events may carry no timing; approximate it from event times until the next detail fetch.
  const restarted = status === "running" && (task.status !== "running" || next.attempt > task.attempt);
  const started = strOrNull(payload.started_at);
  if (started !== undefined) next.started_at = started;
  else if (restarted && event.created_at) next.started_at = event.created_at;
  const completed = strOrNull(payload.completed_at);
  if (completed !== undefined) next.completed_at = completed;
  else if (restarted) next.completed_at = null;
  else if (status && FINISHED_TASK.has(status) && !next.completed_at && event.created_at)
    next.completed_at = event.created_at;
  if (duration === undefined) {
    if (restarted) next.duration_ms = null;
    else if (next.duration_ms === null && next.started_at && next.completed_at) {
      const ms = new Date(next.completed_at).getTime() - new Date(next.started_at).getTime();
      if (Number.isFinite(ms) && ms >= 0) next.duration_ms = ms;
    }
  }
  const error = taskErrorFrom(payload.error);
  if (error !== undefined) next.error = error;
  else if (status === "completed" || status === "running") next.error = null;
  const llm = llmFrom(payload.llm);
  if (llm !== undefined) next.llm = llm;
  if (payload.output_preview === null || isRecord(payload.output_preview)) {
    next.output_preview = payload.output_preview;
  }
  return next;
}

function applyTaskEvent(workflow: WorkflowDetail, event: WorkflowEvent): WorkflowDetail {
  const payload = event.payload;
  const taskId = event.task_id ?? str(payload.task_id);
  const full = isTask(payload.task) ? payload.task : null;
  let tasks = workflow.tasks;
  if (full) {
    const index = tasks.findIndex((t) => t.id === full.id);
    tasks = index === -1 ? [...tasks, full] : tasks.map((t, i) => (i === index ? full : t));
  } else if (taskId) {
    const index = tasks.findIndex((t) => t.id === taskId);
    // Unknown task without a full object: nothing to patch; the next detail refetch adds it.
    if (index === -1) return workflow;
    const existing = tasks[index];
    if (!existing) return workflow;
    const patched =
      event.type === "task.progress"
        ? { ...existing, summary: str(payload.summary) ?? str(payload.message) ?? existing.summary }
        : patchTask(existing, payload, event);
    tasks = tasks.map((t, i) => (i === index ? patched : t));
  } else {
    return workflow;
  }
  const next: WorkflowDetail = { ...workflow, tasks };
  const stages = stagesFrom(payload.stages);
  next.stages = stages ?? deriveStages(workflow.stages, tasks);
  const progress = progressFrom(payload.progress) ?? deriveProgress(next);
  next.progress = sameProgress(progress, workflow.progress) ? workflow.progress : progress;
  return next;
}

function applyWorkflowStatus(workflow: WorkflowDetail, event: WorkflowEvent): WorkflowDetail {
  const payload = event.payload;
  const next: WorkflowDetail = { ...workflow };
  const status = oneOf(payload.status, WORKFLOW_STATUSES);
  if (status) next.status = status;
  const stages = stagesFrom(payload.stages);
  if (stages) next.stages = stages;
  const progress = progressFrom(payload.progress);
  next.progress = progress ?? deriveProgress(next);
  const started = strOrNull(payload.started_at);
  if (started !== undefined) next.started_at = started;
  else if (status === "running" && !next.started_at && event.created_at) next.started_at = event.created_at;
  const completed = strOrNull(payload.completed_at);
  if (completed !== undefined) next.completed_at = completed;
  else if (status && isWorkflowTerminal(status) && !next.completed_at && event.created_at)
    next.completed_at = event.created_at;
  if (payload.error === null) next.error = null;
  else if (isRecord(payload.error)) {
    const code = str(payload.error.code);
    const message = str(payload.error.message);
    if (code !== undefined && message !== undefined) next.error = { code, message };
  }
  if (isRecord(payload.cost)) {
    const input = num(payload.cost.input_tokens);
    const output = num(payload.cost.output_tokens);
    const usd = str(payload.cost.estimated_cost_usd);
    if (input !== undefined && output !== undefined && usd !== undefined)
      next.cost = { input_tokens: input, output_tokens: output, estimated_cost_usd: usd };
  }
  return next;
}

/** Apply one event. Returns the same state object when the event is stale or changes nothing. */
export function applyWorkflowEvent(state: LiveWorkflowState, event: WorkflowEvent): LiveWorkflowState {
  if (!Number.isFinite(event.sequence) || event.sequence <= state.lastSequence) return state;
  let workflow = state.workflow;
  switch (event.type) {
    case "workflow.status":
      workflow = applyWorkflowStatus(workflow, event);
      break;
    case "task.status":
    case "task.progress":
      workflow = applyTaskEvent(workflow, event);
      break;
    case "workflow.report":
      if (isReport(event.payload.report)) workflow = { ...workflow, report: event.payload.report };
      break;
    case "message":
      // Conversation messages do not change the workflow; the hook refreshes the conversation.
      break;
  }
  return { workflow, lastSequence: event.sequence };
}

/** Apply a batch in sequence order (delivery order does not matter). */
export function applyWorkflowEvents(
  state: LiveWorkflowState,
  events: readonly WorkflowEvent[],
): LiveWorkflowState {
  const ordered = [...events].sort((a, b) => a.sequence - b.sequence);
  return ordered.reduce(applyWorkflowEvent, state);
}

/** What a batch means for cached data outside the workflow detail. */
export function eventEffects(events: readonly WorkflowEvent[]): {
  refetchDetail: boolean;
  terminal: boolean;
  messages: boolean;
} {
  let refetchDetail = false;
  let terminal = false;
  let messages = false;
  for (const event of events) {
    if (event.type === "workflow.report") refetchDetail = true;
    if (event.type === "message") messages = true;
    if (event.type === "workflow.status") {
      const status = oneOf(event.payload.status, WORKFLOW_STATUSES);
      if (status && isWorkflowTerminal(status)) {
        terminal = true;
        refetchDetail = true;
      }
    }
  }
  return { refetchDetail, terminal, messages };
}

/** 0-100 for a progress bar; null (indeterminate) while the total is unknown. */
export function progressPercent(progress: WorkflowDetail["progress"]): number | null {
  if (!progress.total) return null;
  return Math.round((Math.min(progress.completed, progress.total) / progress.total) * 100);
}
