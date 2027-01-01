// What the user reviews before approving: documents, answers, checks, approval and listing state.
// Framework-free. The newer server fields may be absent, so every reader has a fallback.
import type { Tone } from "./format.ts";
import type {
  ApplicationApprovalState,
  ApplicationCheck,
  ApplicationDetail,
  ApplicationDocument,
  ApplicationListing,
  ListingState,
} from "./types.ts";

// ----------------------------------------------------------------------------- quality checks

export type CheckArea = "resume" | "cover_letter" | "answers" | "general";

/** Used when an older server response has no `document` on its checks. */
const AREA_BY_KEY: Record<string, CheckArea> = {
  resume: "resume",
  cover_letter: "cover_letter",
  required_answers: "answers",
  sensitive_confirmed: "answers",
  answers_current: "answers",
};

/** Anything unrecognized stays in the general list, so no check is ever hidden. */
export function checkArea(check: ApplicationCheck): CheckArea {
  const { document, key } = check;
  if (document === undefined) return AREA_BY_KEY[key] ?? "general";
  return document === "resume" || document === "cover_letter" || document === "answers"
    ? document
    : "general";
}

export function checksFor(
  application: Pick<ApplicationDetail, "quality">,
  area: CheckArea,
): ApplicationCheck[] {
  return (application.quality?.checks ?? []).filter((check) => checkArea(check) === area);
}

// ----------------------------------------------------------------------------- approval

export function latestDocument(
  documents: readonly ApplicationDocument[],
  type: ApplicationDocument["type"],
): ApplicationDocument | null {
  return documents.reduce<ApplicationDocument | null>(
    (best, doc) => (doc.type === type && (!best || doc.version > best.version) ? doc : best),
    null,
  );
}

/** The server's approval_state, or the same thing derived from the approval records. */
export function approvalState(
  application: Pick<ApplicationDetail, "approval_state" | "approvals">,
): ApplicationApprovalState {
  if (application.approval_state) return application.approval_state;
  const { approvals } = application;
  const found =
    approvals.find((a) => a.status === "active") ??
    [...approvals].sort((a, b) => b.approved_at.localeCompare(a.approved_at))[0];
  return found
    ? { status: found.status, approved_at: found.approved_at, expires_at: found.expires_at, reason: "" }
    : { status: "none", approved_at: null, expires_at: null, reason: "" };
}

const MINUTE = 60_000;
const plural = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;

/** "6 days 23 hours", "3 hours 5 minutes", "less than a minute"; null once the time has passed. */
export function timeRemaining(expiresAt: string | null, now: number): string | null {
  const left = expiresAt ? new Date(expiresAt).getTime() - now : Number.NaN;
  if (!(left > 0)) return null;
  const minutes = Math.floor(left / MINUTE);
  if (minutes < 1) return "less than a minute";
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const parts = days
    ? [plural(days, "day"), hours ? plural(hours, "hour") : ""]
    : [hours ? plural(hours, "hour") : "", minutes % 60 ? plural(minutes % 60, "minute") : ""];
  return parts.filter(Boolean).join(" ");
}

export interface ApprovalView {
  status: ApplicationApprovalState["status"];
  label: string;
  tone: Tone;
  approvedAt: string | null;
  expiresAt: string | null;
  /** Set only while the approval is active and not past its expiry. */
  remaining: string | null;
  /** The documents or answers changed after the user approved them. */
  changed: boolean;
  reason: string;
}

const APPROVAL_LABELS: Record<ApplicationApprovalState["status"], [string, Tone]> = {
  none: ["Not approved", "neutral"],
  active: ["Approved", "success"],
  expired: ["Approval expired", "warning"],
  revoked: ["Approval revoked", "neutral"],
  invalidated: ["Approval no longer valid", "warning"],
  used: ["Approval used for your reported submission", "success"],
};

export function approvalView(
  application: Pick<ApplicationDetail, "approval_state" | "approvals">,
  now: number,
): ApprovalView {
  const state = approvalState(application);
  const remaining = state.status === "active" ? timeRemaining(state.expires_at, now) : null;
  // The page may stay open past the expiry before the server is asked again.
  const status = state.status === "active" && state.expires_at && !remaining ? "expired" : state.status;
  const [label, tone] = APPROVAL_LABELS[status] ?? APPROVAL_LABELS.none;
  return {
    status,
    label,
    tone,
    approvedAt: state.approved_at,
    expiresAt: state.expires_at,
    remaining,
    changed: status === "invalidated",
    reason: state.reason,
  };
}

export interface ApprovalSummary {
  resume: string;
  coverLetter: string;
  applicationUrl: string;
  answers: Array<{ id: string; label: string; text: string; answered: boolean }>;
}

/** Everything the review checksum covers: resume version, cover letter version, and every answer. */
export function approvalSummary(
  application: Pick<
    ApplicationDetail,
    "resume" | "documents" | "cover_letter" | "questions" | "application_url"
  >,
): ApprovalSummary {
  const { resume, cover_letter: letter } = application;
  const resumeDocument = latestDocument(application.documents, "resume");
  return {
    resume: resume
      ? `${resume.filename ?? "Tailored resume"}${resumeDocument ? `, version ${resumeDocument.version}` : ""}`
      : "None",
    coverLetter: letter ? `Version ${letter.version}` : "None",
    applicationUrl: application.application_url || "None",
    answers: [...application.questions]
      .sort((a, b) => a.order - b.order)
      .map((q) => {
        const answered = q.field_type !== "file" && q.answer.text !== "";
        const empty = q.field_type === "file" ? "Attach on the employer site" : "No answer";
        return { id: q.id, label: q.label, text: answered ? q.answer.text : empty, answered };
      }),
  };
}

// ----------------------------------------------------------------------------- listing

const LISTING_COPY: Record<ListingState, [string, Tone]> = {
  open: ["Listing is open", "success"],
  stale: ["Listing has not been confirmed recently", "warning"],
  closed: ["Listing is closed", "danger"],
  unavailable: ["Listing is no longer available", "danger"],
};

export function listingView(listing: ApplicationListing | undefined) {
  if (!listing) return null;
  // An unknown state is treated as unavailable: never claim a listing is open without the server saying so.
  const [title, tone] = LISTING_COPY[listing.state] ?? LISTING_COPY.unavailable;
  return { title, tone, message: listing.message, candidates: listing.candidates ?? [] };
}

// ----------------------------------------------------------------------------- preparation

export function preparationProblem(application: Pick<ApplicationDetail, "preparation">) {
  const preparation = application.preparation;
  if (!preparation || (!preparation.stale && !preparation.last_error)) return null;
  return {
    title: preparation.stale ? "Preparation stopped before finishing" : "The last preparation had a problem",
    message: preparation.last_error || "Start it again to finish preparing this application.",
    attempts: preparation.attempts,
  };
}

// ----------------------------------------------------------------------------- cover letter

/** Blank lines separate paragraphs; single line breaks are kept inside one. */
export function letterParagraphs(text: string): string[] {
  return text
    .replace(/\r\n?/g, "\n")
    .split(/\n[ \t]*\n/)
    .map((p) => p.replace(/^\n+|\s+$/g, ""))
    .filter((p) => p.trim() !== "");
}
