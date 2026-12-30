// Resume generation (tailoring) status, polling, labels and action rules. Framework-free.
import type { Tone } from "./format.ts";
import type {
  ExportFormat,
  GenerationListQuery,
  GenerationStatus,
  PageSize,
  ResumeGeneration,
  ResumeVersionSummary,
  StageStatus,
  TailorDecision,
  TailorInput,
  WorkflowStage,
} from "./types.ts";
import { GENERATION_STATUSES } from "./types.ts";

export const GENERATION_POLL_MS = 1500;
export const PAGE_LIMIT_MIN = 1;
export const PAGE_LIMIT_MAX = 4;
export const PAGE_LIMIT_OPTIONS = [1, 2, 3, 4] as const;

export const PAGE_SIZE_LABELS: Record<PageSize, string> = { A4: "A4", LETTER: "US Letter" };

export const GENERATION_STATUS_LABELS: Record<GenerationStatus, string> = {
  pending: "Queued",
  running: "Preparing",
  completed: "Ready",
  failed: "Failed",
  blocked: "Blocked",
};

export function generationTone(status: GenerationStatus): Tone {
  switch (status) {
    case "completed":
      return "success";
    case "failed":
      return "danger";
    case "blocked":
      return "warning";
    case "pending":
    case "running":
      return "info";
  }
}

export function isGenerationStatus(value: string): value is GenerationStatus {
  return (GENERATION_STATUSES as readonly string[]).includes(value);
}

export function isGenerationTerminal(status: GenerationStatus | null | undefined): boolean {
  return status === "completed" || status === "failed" || status === "blocked";
}

/** TanStack Query refetchInterval: poll every 1.5 s until the status is terminal. */
export function generationPollInterval(status: GenerationStatus | null | undefined): number | false {
  return isGenerationTerminal(status) ? false : GENERATION_POLL_MS;
}

export const DECISION_LABELS: Record<TailorDecision, string> = {
  reuse_original: "Original kept",
  tailored: "Tailored",
};

export function decisionLabel(decision: TailorDecision | null | undefined): string {
  return decision ? DECISION_LABELS[decision] : "Not decided";
}

export function decisionTone(decision: TailorDecision | null | undefined): Tone | "primary" {
  if (decision === "tailored") return "primary";
  return "neutral";
}

export function qualityLabel(passed: boolean | null | undefined): { label: string; tone: Tone } {
  if (passed === true) return { label: "Quality passed", tone: "success" };
  if (passed === false) return { label: "Quality failed", tone: "danger" };
  return { label: "Quality not checked", tone: "neutral" };
}

/**
 * Provider badge. Without real AI rephrasing (mock provider, or `rephrasing_source: "none"`) the
 * wording is copied from verified facts and only selection and ordering changed.
 */
export function generationProviderLabel(
  generation: Pick<ResumeGeneration, "provider" | "rephrasing_source">,
): { label: string; tone: Tone; demo: boolean } {
  if (generation.provider.is_mock || generation.rephrasing_source === "none") {
    return { label: "Demo mode — no AI rephrasing", tone: "warning", demo: true };
  }
  const { name, model } = generation.provider;
  const title = name ? name.charAt(0).toUpperCase() + name.slice(1) : "AI";
  return { label: model ? `${title} · ${model}` : title, tone: "info", demo: false };
}

/** "2 of 2 pages", "3 pages (limit 2)"; "—" when unknown. */
export function pageCountLabel(pageCount: number | null | undefined, pageLimit?: number | null): string {
  if (typeof pageCount !== "number") return "—";
  const pages = `${pageCount} page${pageCount === 1 ? "" : "s"}`;
  if (typeof pageLimit !== "number") return pages;
  return pageCount <= pageLimit
    ? `${pageCount} of ${pageLimit} page${pageLimit === 1 ? "" : "s"}`
    : `${pages} (limit ${pageLimit})`;
}

/** Why "Accept and save as version" is unavailable, or null when it can be used. */
export function acceptBlockReason(
  generation: Pick<ResumeGeneration, "status" | "quality" | "accepted_at" | "document">,
): string | null {
  if (generation.accepted_at) return "Already saved as a resume version.";
  if (generation.status === "pending" || generation.status === "running")
    return "Available when the resume is ready.";
  if (generation.status === "failed") return "This generation failed. Regenerate to try again.";
  if (generation.status === "blocked" || generation.quality?.passed === false)
    return "Quality checks failed. Fix the blocking issues before saving.";
  if (!generation.document) return "There is no resume to save.";
  return null;
}

/** Export needs a finished document. */
export function canExport(generation: Pick<ResumeGeneration, "status" | "document">): boolean {
  return (
    generation.document !== null && isGenerationTerminal(generation.status) && generation.status !== "failed"
  );
}

/** Body for "Regenerate": same job and options, forced. Null when the job no longer exists. */
export function regenerateInput(
  generation: Pick<ResumeGeneration, "job" | "options">,
  overrides: Partial<Pick<TailorInput, "page_limit" | "page_size">> = {},
): TailorInput | null {
  if (!generation.job) return null;
  return {
    job_id: generation.job.id,
    page_limit: overrides.page_limit ?? generation.options.page_limit,
    page_size: overrides.page_size ?? generation.options.page_size,
    force: true,
  };
}

/** Parse a page limit typed or selected by the user: 1-4, or null with an error message. */
export function parsePageLimit(raw: string): { value: number | null; error?: string } {
  const text = raw.trim();
  if (!text) return { value: null };
  if (!/^\d+$/.test(text)) return { value: null, error: "Enter a whole number of pages." };
  const value = Number(text);
  if (value < PAGE_LIMIT_MIN || value > PAGE_LIMIT_MAX)
    return { value: null, error: `Choose ${PAGE_LIMIT_MIN} to ${PAGE_LIMIT_MAX} pages.` };
  return { value };
}

/**
 * Progress steps for a running generation. The API reports only pending/running/terminal, so the
 * steps match those states and never claim a finer stage than the server reported.
 */
export function generationProgressSteps(status: GenerationStatus): WorkflowStage[] {
  const done = isGenerationTerminal(status);
  const failed = status === "failed" || status === "blocked";
  const queued: StageStatus = status === "pending" ? "running" : "completed";
  const working: StageStatus =
    status === "pending" ? "pending" : status === "running" ? "running" : failed ? "failed" : "completed";
  const ready: StageStatus = done ? (failed ? "skipped" : "completed") : "pending";
  return [
    { key: "queued", label: "Waiting for a worker", status: queued },
    {
      key: "tailoring",
      label: "Selecting and ordering verified content, quality checks, page layout",
      status: working,
    },
    { key: "ready", label: "Ready to review", status: ready },
  ];
}

/** Uploads tab: tailored versions are generated, never analyzed, and cannot become the master. */
export function isTailoredVersion(version: Pick<ResumeVersionSummary, "kind"> | null | undefined): boolean {
  return version?.kind === "tailored";
}

/** Poll a version while its analysis runs. Tailored versions are never analyzed, so never poll them. */
export function isVersionAnalyzing(
  version: Pick<ResumeVersionSummary, "kind" | "extraction_status"> | null | undefined,
): boolean {
  if (!version || isTailoredVersion(version)) return false;
  return version.extraction_status === "pending" || version.extraction_status === "processing";
}

/** Fallback download name when the server sends no Content-Disposition filename. */
export function exportFileName(format: ExportFormat, label?: string | null): string {
  const slug =
    (label ?? "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 60) || "resume";
  return `${slug}.${format}`;
}

// ----------------------------------------------------------------------------- Resume Studio URL state

export const STUDIO_TABS = ["uploads", "master", "tailored"] as const;
export type StudioTab = (typeof STUDIO_TABS)[number];

export function parseStudioTab(value: string | null | undefined): StudioTab {
  return (STUDIO_TABS as readonly string[]).includes(value ?? "") ? (value as StudioTab) : "uploads";
}

/** `/resumes?tab=...`, keeping other parameters (for example `version`) only on the uploads tab. */
export function studioHref(tab: StudioTab, extra: Record<string, string | null | undefined> = {}): string {
  const params = new URLSearchParams({ tab });
  for (const [key, value] of Object.entries(extra)) if (value) params.set(key, value);
  return `/resumes?${params.toString()}`;
}

/** Tailored tab filters ("" = any) -> list query. */
export interface GenerationFilters {
  status: GenerationStatus | "";
  accepted: "" | "yes" | "no";
  page: number;
}

export function generationListQuery(filters: GenerationFilters): GenerationListQuery {
  const query: GenerationListQuery = { page: Math.max(1, Math.floor(filters.page) || 1) };
  if (filters.status) query.status = filters.status;
  if (filters.accepted) query.accepted = filters.accepted === "yes";
  return query;
}
