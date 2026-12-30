// Labels and formatting for workflows, tasks, agents, providers and costs.
import type { Tone } from "./format.ts";
import type {
  AgentKind,
  AgentRuntimeStatus,
  StageStatus,
  TaskStatus,
  TokenCost,
  WorkflowStatus,
  WorkflowSummary,
} from "./types.ts";

/** The phase this frontend implements. Agents with a later phase are shown but not usable. */
export const CURRENT_PHASE = 3;

export const WORKFLOW_STATUS_LABELS: Record<WorkflowStatus, string> = {
  planning: "Planning",
  running: "Running",
  completed: "Completed",
  completed_with_errors: "Completed with errors",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function workflowTone(status: WorkflowStatus): Tone {
  switch (status) {
    case "completed":
      return "success";
    case "completed_with_errors":
      return "warning";
    case "failed":
      return "danger";
    case "cancelled":
      return "neutral";
    case "planning":
    case "running":
      return "info";
  }
}

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  pending: "Waiting",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  retry_scheduled: "Retry scheduled",
  blocked: "Blocked",
  awaiting_approval: "Awaiting approval",
  cancelled: "Cancelled",
  skipped: "Skipped",
};

export function taskTone(status: TaskStatus): Tone {
  switch (status) {
    case "completed":
      return "success";
    case "failed":
      return "danger";
    case "running":
    case "retry_scheduled":
      return "info";
    case "blocked":
    case "awaiting_approval":
      return "warning";
    case "pending":
    case "cancelled":
    case "skipped":
      return "neutral";
  }
}

export const STAGE_STATUS_LABELS: Record<StageStatus, string> = {
  pending: "Not started",
  running: "In progress",
  completed: "Done",
  failed: "Failed",
  skipped: "Skipped",
};

export const AGENT_KIND_LABELS: Record<AgentKind, string> = {
  deterministic: "Deterministic",
  llm: "LLM",
  hybrid: "Hybrid",
};

export const AGENT_STATUS_LABELS: Record<AgentRuntimeStatus, string> = {
  idle: "Idle",
  running: "Running",
  waiting: "Waiting",
  failed: "Failed",
};

export function agentStatusTone(status: AgentRuntimeStatus): Tone {
  if (status === "running") return "info";
  if (status === "waiting") return "warning";
  if (status === "failed") return "danger";
  return "neutral";
}

/** The stage that stands for Phase 4+ work; always skipped in Phase 3. */
export const LATER_PHASES_STAGE = "later_phases";

/** Earliest phase among the skipped outcomes, else the next phase. Used for "Phase N" badges. */
export function laterPhase(
  skipped: ReadonlyArray<{ available_in_phase: number }> | null | undefined,
): number {
  const phases = (skipped ?? []).map((s) => s.available_in_phase).filter((n) => Number.isFinite(n));
  return phases.length ? Math.min(...phases) : CURRENT_PHASE + 1;
}

/** "850 ms", "4.2 s", "3 min 05 s", "1 h 02 min"; "—" when unknown. */
export function formatDuration(ms: number | null | undefined): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`;
  const totalSeconds = Math.round(seconds);
  const minutes = Math.floor(totalSeconds / 60);
  if (minutes < 60) return `${minutes} min ${String(totalSeconds % 60).padStart(2, "0")} s`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

/** Elapsed time between two ISO instants (end defaults to now). */
export function elapsedMs(
  start: string | null | undefined,
  end: string | null | undefined,
  now: Date = new Date(),
): number | null {
  if (!start) return null;
  const from = new Date(start).getTime();
  const to = end ? new Date(end).getTime() : now.getTime();
  if (Number.isNaN(from) || Number.isNaN(to)) return null;
  return Math.max(0, to - from);
}

const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function formatTokens(count: number | null | undefined): string {
  return typeof count === "number" && Number.isFinite(count) ? integer.format(count) : "—";
}

/** The backend sends USD as a decimal string; show "$0.0123" (up to 4 decimals), "$0.00" for zero. */
export function formatUsd(value: string | number | null | undefined): string {
  const amount = typeof value === "number" ? value : Number.parseFloat(value ?? "");
  if (!Number.isFinite(amount)) return "—";
  if (amount === 0) return "$0.00";
  const digits = Math.abs(amount) < 0.01 ? 4 : 2;
  return `$${amount.toFixed(digits)}`;
}

export function costSummary(cost: TokenCost): string {
  return `${formatTokens(cost.input_tokens)} in · ${formatTokens(cost.output_tokens)} out · ${formatUsd(cost.estimated_cost_usd)}`;
}

/** "Gemini · gemini-2.5-flash", or the demo-mode label when the server uses the mock provider. */
export function providerLabel(provider: WorkflowSummary["provider"]): { label: string; tone: Tone } {
  if (provider.is_mock) return { label: "Demo mode — mock AI", tone: "warning" };
  const name = provider.name ? provider.name.charAt(0).toUpperCase() + provider.name.slice(1) : "AI";
  return { label: provider.model ? `${name} · ${provider.model}` : name, tone: "info" };
}

/** 0-1 fraction -> "93%"; null when there were no runs. */
export function formatRate(rate: number | null | undefined): string {
  if (typeof rate !== "number" || !Number.isFinite(rate)) return "No runs";
  const percent = rate <= 1 ? rate * 100 : rate;
  return `${Math.round(percent)}%`;
}

export const OUTPUT_PREVIEW_LIMIT = 4000;

/** Pretty JSON for a task's output preview, cut to `limit` characters. */
export function formatPreview(
  value: unknown,
  limit = OUTPUT_PREVIEW_LIMIT,
): { text: string; truncated: boolean } {
  let text: string;
  try {
    text = JSON.stringify(value, null, 2) ?? "null";
  } catch {
    text = "[Preview could not be displayed]";
  }
  if (text.length <= limit) return { text, truncated: false };
  return { text: `${text.slice(0, limit)}\n…`, truncated: true };
}

/** Today's tokens against the daily budget; null percent when no budget is set (0). */
export function budgetUsage(
  todayTokens: number,
  budget: number,
): { percent: number | null; over: boolean; remaining: number | null } {
  if (!Number.isFinite(budget) || budget <= 0) return { percent: null, over: false, remaining: null };
  const percent = Math.round((todayTokens / budget) * 100);
  return {
    percent: Math.min(100, percent),
    over: todayTokens > budget,
    remaining: Math.max(0, budget - todayTokens),
  };
}

/** Intent chips for the live workflow card, in a stable order. Empty groups are omitted. */
export function intentChips(intent: WorkflowSummary["intent"]): Array<{ group: string; values: string[] }> {
  if (!intent) return [];
  const groups: Array<{ group: string; values: string[] }> = [
    { group: "Roles", values: [...intent.roles, ...intent.alternative_roles] },
    { group: "Locations", values: intent.locations },
    { group: "Work modes", values: intent.work_modes.map(humanizeToken) },
    { group: "Experience", values: intent.experience_levels.map(humanizeToken) },
    {
      group: "Freshness",
      values: intent.freshness_days ? [`Posted in the last ${plural(intent.freshness_days, "day")}`] : [],
    },
    { group: "Target", values: intent.target_count ? [plural(intent.target_count, "job")] : [] },
    { group: "Required skills", values: intent.required_skills },
    { group: "Preferred skills", values: intent.preferred_skills },
    { group: "Companies", values: intent.company_include },
    { group: "Excluded companies", values: intent.company_exclude },
  ];
  if (intent.max_years_experience !== null)
    groups.splice(4, 0, {
      group: "Max experience",
      values: [`Up to ${plural(intent.max_years_experience, "year")}`],
    });
  return groups.filter((g) => g.values.length > 0);
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function humanizeToken(value: string): string {
  const spaced = value.replace(/[_-]+/g, " ").trim();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export const ACTIVITY_POLL_BUSY_MS = 3000;
export const ACTIVITY_POLL_IDLE_MS = 30_000;

/** Activity refresh: 3 s while a workflow runs, 30 s otherwise, paused while the tab is hidden. */
export function activityPollInterval(workflowsRunning: number, visible: boolean): number | false {
  if (!visible) return false;
  return workflowsRunning > 0 ? ACTIVITY_POLL_BUSY_MS : ACTIVITY_POLL_IDLE_MS;
}

/** "Mar 10" for a calendar date ("2026-03-10"), without shifting it into the local time zone. */
export function formatDay(date: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  if (!match) return date;
  const utc = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  return utc.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}
