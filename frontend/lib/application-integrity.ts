// Earlier-application checks, earlier submissions, ended approvals and concurrent changes.
// Framework-free. The server fields may be absent, so every reader has a fallback.
import { isApiError } from "./api/errors.ts";
import type { Tone } from "./format.ts";
import type { ApplicationDetail, DuplicateLevel, DuplicateMatch } from "./types.ts";

const DUPLICATE_COPY: Record<DuplicateLevel, [string, Tone]> = {
  strong: ["Already applied - strong match", "danger"],
  possible: ["Possible duplicate - please review", "warning"],
  none: ["No known earlier application", "neutral"],
};

export interface DuplicateView {
  level: DuplicateLevel;
  title: string;
  tone: Tone;
  message: string;
  matches: DuplicateMatch[];
}

/**
 * Null when the server sent neither `duplicate` nor a warning: nothing is known, so nothing is
 * claimed. An unrecognized level is shown for review.
 */
export function duplicateView(
  application: Pick<ApplicationDetail, "duplicate" | "duplicate_warning">,
): DuplicateView | null {
  const { duplicate, duplicate_warning: warning } = application;
  if (!duplicate && !warning) return null;
  const sent = duplicate?.level ?? "possible";
  const level: DuplicateLevel = Object.hasOwn(DUPLICATE_COPY, sent) ? sent : "possible";
  const [title, tone] = DUPLICATE_COPY[level];
  return {
    level,
    title,
    tone,
    message: (duplicate ? duplicate.message : warning) ?? "",
    matches: duplicate?.matches ?? [],
  };
}

/** The request body of mark-submitted. `already_submitted` is sent only when explicitly true. */
export function markSubmittedBody(reference?: string, alreadySubmitted?: boolean) {
  const trimmed = reference?.trim();
  return {
    ...(trimmed ? { confirmation_reference: trimmed } : {}),
    ...(alreadySubmitted === true ? { already_submitted: true } : {}),
  };
}

// Reasons about the listing itself. Anything else keeps the documents title.
const LISTING_REASON = /\bclosed\b|\bolder\b|no longer (available|open)|\bunavailable\b|\bstale\b/i;

export function endedApprovalTitle(reason: string): string {
  return LISTING_REASON.test(reason) ? "Your approval ended" : "Documents changed since you approved";
}

/** The application was changed by someone else while this request ran. */
export function isConflict(error: unknown): boolean {
  return isApiError(error) && error.status === 409 && error.code === "conflict";
}
