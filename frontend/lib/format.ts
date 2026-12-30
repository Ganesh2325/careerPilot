// Display formatting. Every function returns null (or a neutral label) when data is missing:
// nothing here fills in values the server did not send.
import type { ExtractionStatus, Job, JobSalary, JobWorkMode, SearchRunStatus } from "./types.ts";

const DAY_MS = 24 * 60 * 60 * 1000;
const LOCALE = "en-US";

function parse(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(iso: string | null | undefined): string {
  const date = parse(iso);
  return date ? date.toLocaleDateString(LOCALE, { year: "numeric", month: "short", day: "numeric" }) : "—";
}

export function formatDateTime(iso: string | null | undefined): string {
  const date = parse(iso);
  return date
    ? date.toLocaleString(LOCALE, {
        year: "numeric",
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "—";
}

/** Whole calendar-agnostic days between two instants (floor), never negative. */
export function daysBetween(from: Date, to: Date): number {
  return Math.max(0, Math.floor((to.getTime() - from.getTime()) / DAY_MS));
}

/** "today", "yesterday", "3 days ago", "2 months ago", "1 year ago". */
export function relativeTime(iso: string | null | undefined, now: Date = new Date()): string | null {
  const date = parse(iso);
  if (!date) return null;
  const minutes = Math.floor((now.getTime() - date.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  const days = daysBetween(date, now);
  if (days < 1) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days} days ago`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months} month${months === 1 ? "" : "s"} ago`;
  const years = Math.floor(days / 365);
  return `${years} year${years === 1 ? "" : "s"} ago`;
}

/** Day-level relative label for job dates: "today", "yesterday", "3 days ago". */
export function relativeDay(iso: string | null | undefined, now: Date = new Date()): string | null {
  const date = parse(iso);
  if (!date) return null;
  const days = daysBetween(date, now);
  if (days === 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days} days ago`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months} month${months === 1 ? "" : "s"} ago`;
  const years = Math.floor(days / 365);
  return `${years} year${years === 1 ? "" : "s"} ago`;
}

/** Posting date and discovery date are different facts; show which one we know. */
export function postedLabel(
  job: Pick<Job, "posted_at" | "first_discovered_at">,
  now: Date = new Date(),
): string {
  const posted = relativeDay(job.posted_at, now);
  if (posted) return `Posted ${posted}`;
  const found = relativeDay(job.first_discovered_at, now);
  return found ? `Posting date unknown · found ${found}` : "Posting date unknown";
}

export function verifiedLabel(job: Pick<Job, "last_verified_at">, now: Date = new Date()): string {
  const verified = relativeDay(job.last_verified_at, now);
  return verified ? `Verified ${verified}` : "Not verified yet";
}

export type Tone = "neutral" | "info" | "success" | "warning" | "danger";

export function freshnessBadge(job: Pick<Job, "freshness" | "status">): { label: string; tone: Tone } {
  if (job.status === "closed") return { label: "Closed", tone: "danger" };
  if (job.freshness.is_stale || job.status === "stale") return { label: "May be stale", tone: "warning" };
  switch (job.freshness.status) {
    case "new":
      return { label: "New", tone: "success" };
    case "recent":
      return { label: "Recent", tone: "info" };
    case "older":
      return { label: "Older", tone: "neutral" };
    case "unknown_posting_date":
      return { label: "Date unknown", tone: "neutral" };
  }
}

const PERIOD_LABELS: Record<string, string> = { year: "year", month: "month", hour: "hour" };

function formatAmount(amount: number, currency: string | null): string {
  if (currency && /^[A-Z]{3}$/.test(currency)) {
    try {
      return new Intl.NumberFormat(LOCALE, { style: "currency", currency, maximumFractionDigits: 0 }).format(
        amount,
      );
    } catch {
      // Unknown ISO code: fall through to a plain number with the code.
    }
  }
  const plain = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 }).format(amount);
  return currency ? `${currency} ${plain}` : plain;
}

/** Salary as published, or null. Uses the structured range when present, else the source text. */
export function formatSalary(salary: JobSalary | null | undefined): string | null {
  if (!salary) return null;
  const { min, max, currency, period, text } = salary;
  const hasMin = typeof min === "number" && Number.isFinite(min);
  const hasMax = typeof max === "number" && Number.isFinite(max);
  let range: string | null = null;
  if (hasMin && hasMax)
    range =
      min === max
        ? formatAmount(min, currency)
        : `${formatAmount(min, currency)}–${formatAmount(max, currency)}`;
  else if (hasMin) range = `From ${formatAmount(min, currency)}`;
  else if (hasMax) range = `Up to ${formatAmount(max, currency)}`;
  if (range) return period && PERIOD_LABELS[period] ? `${range} / ${PERIOD_LABELS[period]}` : range;
  const trimmed = text?.trim();
  return trimmed ? trimmed : null;
}

export function experienceLabel(experience: Job["experience"] | null | undefined): string | null {
  if (!experience) return null;
  const { min_years: min, max_years: max, text } = experience;
  const years = (n: number) => `${n} year${n === 1 ? "" : "s"}`;
  if (typeof min === "number" && typeof max === "number")
    return min === max ? years(min) : `${min}–${years(max)}`;
  if (typeof min === "number") return `${min}+ years`;
  if (typeof max === "number") return `Up to ${years(max)}`;
  const trimmed = text?.trim();
  return trimmed ? trimmed : null;
}

export const WORK_MODE_LABELS: Record<JobWorkMode, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
  unknown: "Work mode not stated",
};

/** "full_time" -> "Full time". */
export function humanize(value: string | null | undefined): string {
  if (!value) return "";
  const spaced = value.replace(/[_-]+/g, " ").trim();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const EXTRACTION_STATUS_LABELS: Record<ExtractionStatus, string> = {
  pending: "Waiting to analyze",
  processing: "Analyzing",
  completed: "Analyzed",
  failed: "Analysis failed",
};

export function extractionTone(status: ExtractionStatus | null | undefined): Tone {
  if (status === "completed") return "success";
  if (status === "failed") return "danger";
  if (status === "pending" || status === "processing") return "info";
  return "neutral";
}

export function isExtractionTerminal(status: ExtractionStatus | null | undefined): boolean {
  return status === "completed" || status === "failed";
}

export const SEARCH_RUN_STATUS_LABELS: Record<SearchRunStatus, string> = {
  pending: "Queued",
  running: "Running",
  completed: "Completed",
  completed_with_errors: "Completed with errors",
  failed: "Failed",
};

export function isSearchRunTerminal(status: SearchRunStatus | null | undefined): boolean {
  return status === "completed" || status === "completed_with_errors" || status === "failed";
}

export function searchRunTone(status: SearchRunStatus): Tone {
  if (status === "completed") return "success";
  if (status === "completed_with_errors") return "warning";
  if (status === "failed") return "danger";
  return "info";
}

/** Split text into 1-based numbered lines (the backend numbers extracted text the same way). */
export function numberedLines(text: string): Array<{ number: number; text: string }> {
  if (!text) return [];
  return text.split("\n").map((line, index) => ({ number: index + 1, text: line }));
}
