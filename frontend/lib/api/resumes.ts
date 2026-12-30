// /api/v1/resumes/* (backend/apps/resumes/api.py).
import type {
  Resume,
  ResumeDetail,
  ResumeVersionDetail,
  ResumeVersionSummary,
  UploadResult,
} from "../types.ts";
import type { DownloadResult } from "./client.ts";
import { api } from "./instance.ts";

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
