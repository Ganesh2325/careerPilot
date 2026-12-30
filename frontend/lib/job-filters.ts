// Discover Jobs filters <-> URL query string <-> GET /jobs/ query parameters.
import type { QueryParams } from "./api/client.ts";
import {
  JOB_STATUSES,
  JOB_USER_STATES,
  type JobStatus,
  type JobUserState,
  type JobWorkMode,
} from "./types.ts";

export const JOB_PAGE_SIZE = 25;
export const JOB_ORDERINGS = ["-first_discovered_at", "-posted_at", "-match_score", "title"] as const;
export type JobOrdering = (typeof JOB_ORDERINGS)[number];
export const DEFAULT_ORDERING: JobOrdering = "-first_discovered_at";
export const FILTER_WORK_MODES = [
  "remote",
  "hybrid",
  "onsite",
  "unknown",
] as const satisfies readonly JobWorkMode[];
export const FRESHNESS_OPTIONS = [1, 3, 7, 14, 30] as const;

export const ORDERING_LABELS: Record<JobOrdering, string> = {
  "-first_discovered_at": "Recently found",
  "-posted_at": "Recently posted",
  "-match_score": "Best match",
  title: "Title (A–Z)",
};

export interface JobFilters {
  q: string;
  company: string;
  location: string;
  work_mode: JobWorkMode[];
  source: string;
  freshness_days: number | null;
  /** Only jobs with a match score at or above this (0-100). */
  min_score: number | null;
  status: JobStatus | null;
  user_state: JobUserState | null;
  include_rejected: boolean;
  ordering: JobOrdering;
  page: number;
}

export const EMPTY_FILTERS: JobFilters = {
  q: "",
  company: "",
  location: "",
  work_mode: [],
  source: "",
  freshness_days: null,
  min_score: null,
  status: null,
  user_state: null,
  include_rejected: false,
  ordering: DEFAULT_ORDERING,
  page: 1,
};

interface ParamReader {
  get(name: string): string | null;
}

function oneOf<T extends string>(value: string | null, allowed: readonly T[]): T | null {
  return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : null;
}

function positiveInt(value: string | null, max: number, min = 1): number | null {
  if (!value || !/^\d+$/.test(value)) return null;
  const n = Number(value);
  return n >= min && n <= max ? n : null;
}

const text = (value: string | null, max = 200) => (value ?? "").trim().slice(0, max);

/** Parse URL search params into filters. Unknown or invalid values fall back to defaults. */
export function parseJobFilters(params: ParamReader): JobFilters {
  const modes = (params.get("work_mode") ?? "")
    .split(",")
    .map((m) => oneOf(m.trim(), FILTER_WORK_MODES))
    .filter((m): m is (typeof FILTER_WORK_MODES)[number] => m !== null);
  return {
    q: text(params.get("q")),
    company: text(params.get("company")),
    location: text(params.get("location")),
    work_mode: [...new Set(modes)],
    source: text(params.get("source"), 64),
    freshness_days: positiveInt(params.get("freshness_days"), 365),
    min_score: positiveInt(params.get("min_score"), 100, 0),
    status: oneOf(params.get("status"), JOB_STATUSES),
    user_state: oneOf(params.get("user_state"), JOB_USER_STATES),
    include_rejected: params.get("include_rejected") === "true",
    ordering: oneOf(params.get("ordering"), JOB_ORDERINGS) ?? DEFAULT_ORDERING,
    page: positiveInt(params.get("page"), 10_000) ?? 1,
  };
}

/** Filters -> URL query string (without "?"). Defaults are omitted to keep URLs short. */
export function serializeJobFilters(filters: JobFilters): string {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.company) params.set("company", filters.company);
  if (filters.location) params.set("location", filters.location);
  if (filters.work_mode.length) params.set("work_mode", filters.work_mode.join(","));
  if (filters.source) params.set("source", filters.source);
  if (filters.freshness_days) params.set("freshness_days", String(filters.freshness_days));
  if (filters.min_score !== null) params.set("min_score", String(filters.min_score));
  if (filters.status) params.set("status", filters.status);
  if (filters.user_state) params.set("user_state", filters.user_state);
  if (filters.include_rejected) params.set("include_rejected", "true");
  if (filters.ordering !== DEFAULT_ORDERING) params.set("ordering", filters.ordering);
  if (filters.page > 1) params.set("page", String(filters.page));
  return params.toString();
}

/** Filters -> GET /jobs/ query parameters. */
export function jobListQuery(filters: JobFilters): QueryParams {
  return {
    q: filters.q || undefined,
    company: filters.company || undefined,
    location: filters.location || undefined,
    work_mode: filters.work_mode.length ? filters.work_mode : undefined,
    source: filters.source || undefined,
    freshness_days: filters.freshness_days ?? undefined,
    min_score: filters.min_score ?? undefined,
    status: filters.status ?? undefined,
    user_state: filters.user_state ?? undefined,
    // Viewing rejected jobs implies including them.
    include_rejected: filters.include_rejected || filters.user_state === "rejected" ? "true" : undefined,
    ordering: filters.ordering,
    page: filters.page,
    page_size: JOB_PAGE_SIZE,
  };
}

/** Apply a change; any change other than the page itself goes back to page 1. */
export function updateFilters(current: JobFilters, patch: Partial<JobFilters>): JobFilters {
  const next = { ...current, ...patch };
  if (!("page" in patch)) next.page = 1;
  return next;
}

export function activeFilterCount(filters: JobFilters): number {
  let count = 0;
  if (filters.q) count += 1;
  if (filters.company) count += 1;
  if (filters.location) count += 1;
  if (filters.work_mode.length) count += 1;
  if (filters.source) count += 1;
  if (filters.freshness_days) count += 1;
  if (filters.min_score !== null) count += 1;
  if (filters.status) count += 1;
  if (filters.user_state) count += 1;
  if (filters.include_rejected) count += 1;
  return count;
}

export function pageCount(total: number, pageSize = JOB_PAGE_SIZE): number {
  return Math.max(1, Math.ceil(total / pageSize));
}
