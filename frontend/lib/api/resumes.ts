// /api/v1/resumes/* (backend/apps/resumes/api.py). Phase 4 adds the master document, tailoring,
// generations, change revert/restore, accept, and PDF/DOCX export.
import type {
  ExportFormat,
  GenerationListQuery,
  MasterDocumentResponse,
  Paginated,
  Resume,
  ResumeDetail,
  ResumeGeneration,
  ResumeGenerationSummary,
  ResumeVersionDetail,
  ResumeVersionSummary,
  TailorInput,
  UploadResult,
} from "../types.ts";
import type { DownloadResult } from "./client.ts";
import { api } from "./instance.ts";

const enc = encodeURIComponent;
const generation = (id: string, action = "") => `/resumes/generations/${enc(id)}/${action}`;

/** Accept header for an export: the file type, plus JSON so error bodies still parse. */
export const EXPORT_ACCEPT: Record<ExportFormat, string> = {
  pdf: "application/pdf, application/json",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document, application/json",
};

export function listResumes(): Promise<Resume[]> {
  return api().request<Resume[]>("/resumes/");
}

/** Multipart upload; pass resumeId to add a new version to an existing resume. */
export function uploadResume(file: Blob, filename: string, resumeId?: string): Promise<UploadResult> {
  const form = new FormData();
  form.append("file", file, filename);
  if (resumeId) form.append("resume_id", resumeId);
  return api().request<UploadResult>("/resumes/upload/", { method: "POST", formData: form });
}

export function getResume(id: string): Promise<ResumeDetail> {
  return api().request<ResumeDetail>(`/resumes/${encodeURIComponent(id)}/`);
}

export function updateResume(
  id: string,
  body: { title?: string; is_master?: boolean },
): Promise<ResumeDetail> {
  return api().request<ResumeDetail>(`/resumes/${encodeURIComponent(id)}/`, { method: "PATCH", json: body });
}

export function deleteResume(id: string, permanent: boolean): Promise<void> {
  return api().request<void>(`/resumes/${encodeURIComponent(id)}/`, {
    method: "DELETE",
    query: permanent ? { permanent: "true" } : undefined,
  });
}

export function getResumeVersion(id: string): Promise<ResumeVersionDetail> {
  return api().request<ResumeVersionDetail>(`/resumes/versions/${encodeURIComponent(id)}/`);
}

export function reextractResumeVersion(id: string): Promise<ResumeVersionSummary> {
  return api().request<ResumeVersionSummary>(`/resumes/versions/${encodeURIComponent(id)}/extract/`, {
    method: "POST",
  });
}

export function downloadResumeVersion(id: string): Promise<DownloadResult> {
  return api().download(`/resumes/versions/${encodeURIComponent(id)}/file/`);
}

// ----------------------------------------------------------------------------- Phase 4

/** The master resume built from verified facts. 422 `no_verified_facts` when there are none. */
export function getMasterDocument(): Promise<MasterDocumentResponse> {
  return api().request<MasterDocumentResponse>("/resumes/document/");
}

export function exportMasterDocument(format: ExportFormat): Promise<DownloadResult> {
  return api().download("/resumes/document/export/", { query: { format }, accept: EXPORT_ACCEPT[format] });
}

/**
 * Start (202, usually pending or running) or reuse (200) a generation for a job. Only the
 * provided options are sent. Errors: 403 `email_not_verified`, 422 `no_verified_facts`.
 */
export function tailorResume(input: TailorInput): Promise<ResumeGeneration> {
  const json: TailorInput = { job_id: input.job_id };
  if (input.page_limit !== undefined) json.page_limit = input.page_limit;
  if (input.page_size !== undefined) json.page_size = input.page_size;
  if (input.force) json.force = true;
  return api().request<ResumeGeneration>("/resumes/tailor/", { method: "POST", json });
}

export function listGenerations(
  query: GenerationListQuery = {},
): Promise<Paginated<ResumeGenerationSummary>> {
  return api().request<Paginated<ResumeGenerationSummary>>("/resumes/generations/", {
    query: {
      job_id: query.job_id,
      status: query.status,
      accepted: query.accepted === undefined ? undefined : String(query.accepted),
      page: query.page ?? 1,
    },
  });
}

export function getGeneration(id: string): Promise<ResumeGeneration> {
  return api().request<ResumeGeneration>(generation(id));
}

export function deleteGeneration(id: string): Promise<void> {
  return api().request<void>(generation(id), { method: "DELETE" });
}

/** 409 `not_revertible` when the change cannot be undone. */
export function revertChange(id: string, changeId: string): Promise<ResumeGeneration> {
  return api().request<ResumeGeneration>(generation(id, `changes/${enc(changeId)}/revert/`), {
    method: "POST",
  });
}

export function restoreChange(id: string, changeId: string): Promise<ResumeGeneration> {
  return api().request<ResumeGeneration>(generation(id, `changes/${enc(changeId)}/restore/`), {
    method: "POST",
  });
}

/** Saves the tailored resume as a resume version. 409 `quality_blocked` or `not_completed`. */
export function acceptGeneration(id: string): Promise<ResumeGeneration> {
  return api().request<ResumeGeneration>(generation(id, "accept/"), { method: "POST" });
}

export function exportGeneration(id: string, format: ExportFormat): Promise<DownloadResult> {
  return api().download(generation(id, "export/"), { query: { format }, accept: EXPORT_ACCEPT[format] });
}
