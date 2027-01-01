// Pure application logic: labels, board columns, action gating, filters, polling, answer payloads.
import type { QueryParams } from "./api/client.ts";
import type { Tone } from "./format.ts";
import {
  APPLICATION_STATUSES,
  type AnswerClassification,
  type AnswerInput,
  type ApplicationAction,
  type ApplicationMetrics,
  type ApplicationQuestion,
  type ApplicationReadiness,
  type ApplicationStatus,
  type ReportableStatus,
} from "./types.ts";

export const APPLICATION_STATUS_LABELS: Record<ApplicationStatus, string> = {
  shortlisted: "Shortlisted",
  preparing: "Preparing",
  prepared: "Prepared",
  awaiting_approval: "Awaiting approval",
  approved: "Approved",
  submission_in_progress: "Submission in progress",
  submission_unconfirmed: "Submission unconfirmed",
  submitted: "Submitted",
  application_received: "Application received",
  assessment: "Assessment",
  interview_scheduled: "Interview scheduled",
  interview_completed: "Interview completed",
  offer_received: "Offer received",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
  failed: "Failed",
};

export function statusTone(status: ApplicationStatus): Tone {
  switch (status) {
    case "awaiting_approval":
    case "submission_unconfirmed":
      return "warning";
    case "approved":
    case "submitted":
    case "application_received":
    case "offer_received":
      return "success";
    case "rejected":
    case "failed":
      return "danger";
    case "shortlisted":
    case "withdrawn":
      return "neutral";
    default:
      return "info";
  }
}

export const READINESS_LABELS: Record<ApplicationReadiness, string> = {
  not_prepared: "Not prepared",
  needs_input: "Needs your input",
  blocked: "Blocked",
  ready_for_review: "Ready for review",
};

export const CLASSIFICATION_LABELS: Record<AnswerClassification, string> = {
  verified_profile_value: "From your verified profile",
  user_confirmed_value: "Confirmed by you",
  requires_user_input: "Needs your answer",
  sensitive_confirmation_required: "Sensitive: needs your confirmation",
  unsupported_field: "Fill in on the employer site",
  optional_unanswered: "Not answered",
};

export const BOARD_COLUMNS: ReadonlyArray<{
  key: string;
  label: string;
  statuses: readonly ApplicationStatus[];
}> = [
  { key: "shortlisted", label: "Shortlisted", statuses: ["shortlisted"] },
  { key: "preparing", label: "Preparing", statuses: ["preparing", "prepared", "failed"] },
  { key: "awaiting_approval", label: "Awaiting approval", statuses: ["awaiting_approval"] },
  { key: "approved", label: "Approved", statuses: ["approved"] },
  {
    key: "submitted",
    label: "Submitted",
    statuses: ["submission_in_progress", "submission_unconfirmed", "submitted", "application_received"],
  },
  {
    key: "interview",
    label: "Interview",
    statuses: ["assessment", "interview_scheduled", "interview_completed"],
  },
  { key: "offer", label: "Offer", statuses: ["offer_received"] },
  { key: "closed", label: "Rejected/Withdrawn", statuses: ["rejected", "withdrawn"] },
];

export function groupByColumn<T extends { status: ApplicationStatus }>(items: readonly T[]) {
  return BOARD_COLUMNS.map((column) => ({
    ...column,
    items: items.filter((item) => column.statuses.includes(item.status)),
  }));
}

const METRICS: ReadonlyArray<{ label: string; statuses: readonly ApplicationStatus[] }> = [
  { label: "Prepared", statuses: ["prepared"] },
  { label: "Awaiting review", statuses: ["awaiting_approval"] },
  { label: "Approved", statuses: ["approved"] },
  { label: "Submitted", statuses: ["submitted", "application_received"] },
  { label: "Submission unconfirmed", statuses: ["submission_unconfirmed"] },
  { label: "Interviews", statuses: ["interview_scheduled", "interview_completed"] },
  { label: "Offers", statuses: ["offer_received"] },
  { label: "Rejected", statuses: ["rejected"] },
];

export function metricValues(metrics: ApplicationMetrics): Array<{ label: string; value: number }> {
  return METRICS.map(({ label, statuses }) => ({
    label,
    value: statuses.reduce((sum, status) => sum + (metrics.counts[status] ?? 0), 0),
  }));
}

/** An action is offered only when the server lists it. */
export function can(
  application: { allowed_actions: readonly ApplicationAction[] },
  action: ApplicationAction,
): boolean {
  return application.allowed_actions.includes(action);
}

export const APPLICATION_POLL_MS = 2000;

export function applicationPollInterval(status: ApplicationStatus | undefined): number | false {
  return status === "preparing" ? APPLICATION_POLL_MS : false;
}

export const REPORTABLE_STATUSES: readonly ReportableStatus[] = [
  "submitted",
  "application_received",
  "assessment",
  "interview_scheduled",
  "interview_completed",
  "offer_received",
  "rejected",
];

// ----------------------------------------------------------------------------- filters

export const APPLICATION_PAGE_SIZE = 25;
export const BOARD_PAGE_SIZE = 100;
export type ApplicationsViewMode = "board" | "list";

export interface ApplicationFilters {
  status: ApplicationStatus[];
  q: string;
  location: string;
  source: string;
  min_score: number | null;
  created_after: string;
  page: number;
  view: ApplicationsViewMode;
}

const isStatus = (value: string): value is ApplicationStatus =>
  (APPLICATION_STATUSES as readonly string[]).includes(value);

function integer(value: string | null, min: number, max: number): number | null {
  if (!value || !/^\d+$/.test(value)) return null;
  const n = Number(value);
  return n >= min && n <= max ? n : null;
}

function calendarDate(value: string | null): string {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().startsWith(value) ? value : "";
}

export function parseApplicationFilters(params: { get(name: string): string | null }): ApplicationFilters {
  const statuses = (params.get("status") ?? "").split(",").filter(isStatus);
  return {
    status: [...new Set(statuses)],
    q: (params.get("q") ?? "").trim().slice(0, 200),
    location: (params.get("location") ?? "").trim().slice(0, 200),
    source: (params.get("source") ?? "").trim().slice(0, 64),
    min_score: integer(params.get("min_score"), 0, 100),
    created_after: calendarDate(params.get("created_after")),
    page: integer(params.get("page"), 1, 10_000) ?? 1,
    view: params.get("view") === "list" ? "list" : "board",
  };
}

export function serializeApplicationFilters(filters: ApplicationFilters): string {
  const params = new URLSearchParams();
  if (filters.status.length) params.set("status", filters.status.join(","));
  if (filters.q) params.set("q", filters.q);
  if (filters.location) params.set("location", filters.location);
  if (filters.source) params.set("source", filters.source);
  if (filters.min_score !== null) params.set("min_score", String(filters.min_score));
  if (filters.created_after) params.set("created_after", filters.created_after);
  if (filters.page > 1) params.set("page", String(filters.page));
  if (filters.view === "list") params.set("view", "list");
  return params.toString();
}

export const pageSizeFor = (view: ApplicationsViewMode): number =>
  view === "board" ? BOARD_PAGE_SIZE : APPLICATION_PAGE_SIZE;

export function applicationListQuery(filters: ApplicationFilters): QueryParams {
  return {
    status: filters.status.length ? filters.status.join(",") : undefined,
    q: filters.q || undefined,
    location: filters.location || undefined,
    source: filters.source || undefined,
    min_score: filters.min_score ?? undefined,
    created_after: filters.created_after || undefined,
    page: filters.page,
    page_size: pageSizeFor(filters.view),
  };
}

/** Any change other than the page itself goes back to page 1. */
export function updateApplicationFilters(
  current: ApplicationFilters,
  patch: Partial<ApplicationFilters>,
): ApplicationFilters {
  return { ...current, page: 1, ...patch };
}

export function hasActiveFilters(f: ApplicationFilters): boolean {
  return Boolean(f.status.length || f.q || f.location || f.source || f.min_score !== null || f.created_after);
}

// ----------------------------------------------------------------------------- answers

export interface AnswerDraft {
  /** Undefined until the user edits the field. */
  text?: string;
  /** Always starts unticked. */
  confirm?: boolean;
}

export function needsConfirmation(question: ApplicationQuestion): boolean {
  return (
    question.sensitive ||
    question.answer.requires_confirmation ||
    question.answer.classification === "sensitive_confirmation_required"
  );
}

/**
 * Which answers to send. A field that needs confirmation is only sent with a value when its box
 * is ticked; editing it without ticking is an error. Clearing a value needs no confirmation.
 */
export function buildAnswers(
  questions: readonly ApplicationQuestion[],
  drafts: Readonly<Record<string, AnswerDraft | undefined>>,
): { answers: AnswerInput[]; errors: Record<string, string> } {
  const answers: AnswerInput[] = [];
  const errors: Record<string, string> = {};
  for (const question of questions) {
    const draft = drafts[question.id];
    if (!draft || question.field_type === "file") continue;
    const text = draft.text ?? question.answer.text;
    const changed = text !== question.answer.text;
    const ticked = draft.confirm === true;
    if (!changed && !ticked) continue;
    if (!needsConfirmation(question)) {
      if (changed) answers.push({ question_id: question.id, text, confirm: true });
    } else if (ticked) {
      answers.push({ question_id: question.id, text, confirm: true });
    } else if (!text.trim()) {
      answers.push({ question_id: question.id, text, confirm: false });
    } else {
      errors[question.id] = "Tick the confirmation box to save this answer.";
    }
  }
  return { answers, errors };
}

// ----------------------------------------------------------------------------- follow-up date

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO timestamp -> value for <input type="date"> in local time. */
export function toDateInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Date input value -> ISO timestamp at 09:00 local time, or null when empty or invalid. */
export function fromDateInput(value: string): string | null {
  const d = new Date(`${value}T09:00:00`);
  return value && !Number.isNaN(d.getTime()) ? d.toISOString() : null;
}
