// /api/v1/applications/*
import { markSubmittedBody } from "../application-integrity.ts";
import type {
  AnswerInput,
  ApplicationDetail,
  ApplicationMetrics,
  ApplicationSummary,
  CoverLetterLength,
  CoverLetterTone,
  ExportFormat,
  NewQuestionInput,
  Paginated,
  ReportableStatus,
} from "../types.ts";
import type { DownloadResult, QueryParams } from "./client.ts";
import { api } from "./instance.ts";
import { EXPORT_ACCEPT } from "./resumes.ts";

const enc = encodeURIComponent;
const path = (id: string, action = "") => `/applications/${enc(id)}/${action}`;

function post(id: string, action: string, json?: unknown): Promise<ApplicationDetail> {
  return api().request<ApplicationDetail>(path(id, action), { method: "POST", json });
}

export interface CoverLetterOptions {
  tone?: CoverLetterTone;
  length?: CoverLetterLength;
}

export function listApplications(query: QueryParams): Promise<Paginated<ApplicationSummary>> {
  return api().request<Paginated<ApplicationSummary>>("/applications/", { query });
}

export function getApplicationMetrics(): Promise<ApplicationMetrics> {
  return api().request<ApplicationMetrics>("/applications/metrics/");
}

/** 201, or 200 with the existing active application. 409 `already_applied`. */
export function createApplication(jobId: string): Promise<ApplicationDetail> {
  return api().request<ApplicationDetail>("/applications/", { method: "POST", json: { job_id: jobId } });
}

export function getApplication(id: string): Promise<ApplicationDetail> {
  return api().request<ApplicationDetail>(path(id));
}

export function updateApplication(
  id: string,
  body: { user_notes?: string; next_followup_at?: string | null },
): Promise<ApplicationDetail> {
  return api().request<ApplicationDetail>(path(id), { method: "PATCH", json: body });
}

/** 409 `cannot_delete` after submission. */
export function deleteApplication(id: string): Promise<void> {
  return api().request<void>(path(id), { method: "DELETE" });
}

export const prepareApplication = (id: string, options: CoverLetterOptions = {}) =>
  post(id, "prepare/", options);

export const saveAnswers = (id: string, answers: AnswerInput[]) => post(id, "answers/", { answers });

export const addQuestion = (id: string, question: NewQuestionInput) => post(id, "questions/", question);

export function deleteQuestion(id: string, questionId: string): Promise<ApplicationDetail> {
  return api().request<ApplicationDetail>(path(id, `questions/${enc(questionId)}/`), { method: "DELETE" });
}

export const editCoverLetter = (id: string, text: string) => post(id, "cover-letter/", { text });

export const regenerateCoverLetter = (id: string, options: CoverLetterOptions) =>
  post(id, "cover-letter/", { regenerate: true, ...options });

/** 409 `review_changed` or `quality_blocked`, 422 `missing_answers`. */
export const approveApplication = (id: string, checksum: string) => post(id, "approve/", { checksum });

export const revokeApproval = (id: string) => post(id, "revoke-approval/");

export const rejectApplication = (id: string, reason?: string) =>
  post(id, "reject/", reason ? { reason } : {});

export const withdrawApplication = (id: string, reason?: string) =>
  post(id, "withdraw/", reason ? { reason } : {});

/**
 * `alreadySubmitted` records a submission made earlier, when no approval is active.
 * 409 `approval_required`.
 */
export const markSubmitted = (id: string, reference?: string, alreadySubmitted?: boolean) =>
  post(id, "mark-submitted/", markSubmittedBody(reference, alreadySubmitted));

/** The user's decision that a possible duplicate is a different vacancy. */
export const confirmSeparate = (id: string) => post(id, "confirm-separate/", {});

/** 409 `invalid_transition`. */
export const updateStatus = (id: string, status: ReportableStatus, note?: string) =>
  post(id, "status/", note ? { status, note } : { status });

/** Only a listing the server verifies as the same job. 409 `listing_mismatch`. */
export const relinkApplication = (id: string, jobId: string) => post(id, "relink/", { job_id: jobId });

export function exportCoverLetter(id: string, format: ExportFormat): Promise<DownloadResult> {
  return api().download(path(id, "cover-letter/export/"), {
    query: { format },
    accept: EXPORT_ACCEPT[format],
  });
}
