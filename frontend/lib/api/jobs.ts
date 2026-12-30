// /api/v1/jobs/* (Phase 2 contract).
import type {
  BoardSubscription,
  BoardSubscriptionInput,
  ImportUrlResult,
  Job,
  JobDetail,
  JobSearchInput,
  JobSource,
  ManualJobInput,
  Paginated,
  SearchRun,
} from "../types.ts";
import type { QueryParams } from "./client.ts";
import { api } from "./instance.ts";

const job = (id: string, action = "") => `/jobs/${encodeURIComponent(id)}/${action}`;

export function listJobs(query: QueryParams): Promise<Paginated<Job>> {
  return api().request<Paginated<Job>>("/jobs/", { query });
}

export function getJob(id: string): Promise<JobDetail> {
  return api().request<JobDetail>(job(id));
}

export function saveJob(id: string): Promise<JobDetail> {
  return api().request<JobDetail>(job(id, "save/"), { method: "POST" });
}

export function unsaveJob(id: string): Promise<JobDetail> {
  return api().request<JobDetail>(job(id, "unsave/"), { method: "POST" });
}

export function rejectJob(id: string, reason?: string): Promise<JobDetail> {
  return api().request<JobDetail>(job(id, "reject/"), {
    method: "POST",
    json: reason ? { reason } : {},
  });
}

export function restoreJob(id: string): Promise<JobDetail> {
  return api().request<JobDetail>(job(id, "restore/"), { method: "POST" });
}

export function verifyJob(id: string): Promise<JobDetail> {
  return api().request<JobDetail>(job(id, "verify/"), { method: "POST" });
}

export function resolveDuplicate(
  id: string,
  otherId: string,
  decision: "duplicate" | "not_duplicate",
): Promise<JobDetail> {
  return api().request<JobDetail>(job(id, "duplicates/resolve/"), {
    method: "POST",
    json: { other_id: otherId, decision },
  });
}

export function createManualJob(body: ManualJobInput): Promise<JobDetail> {
  return api().request<JobDetail>("/jobs/manual/", { method: "POST", json: body });
}

export function importJobFromUrl(url: string): Promise<ImportUrlResult> {
  return api().request<ImportUrlResult>("/jobs/import-url/", { method: "POST", json: { url } });
}

export function listJobSources(): Promise<JobSource[]> {
  return api().request<JobSource[]>("/jobs/sources/");
}

export function listBoardSubscriptions(): Promise<Paginated<BoardSubscription>> {
  return api().request<Paginated<BoardSubscription>>("/jobs/board-subscriptions/", {
    query: { page_size: 100 },
  });
}

export function addBoardSubscription(body: BoardSubscriptionInput): Promise<BoardSubscription> {
  return api().request<BoardSubscription>("/jobs/board-subscriptions/", { method: "POST", json: body });
}

export function deleteBoardSubscription(id: string): Promise<void> {
  return api().request<void>(`/jobs/board-subscriptions/${encodeURIComponent(id)}/`, { method: "DELETE" });
}

export function startJobSearch(body: JobSearchInput): Promise<SearchRun> {
  return api().request<SearchRun>("/jobs/search/", { method: "POST", json: body });
}

export function listSearchRuns(page = 1): Promise<Paginated<SearchRun>> {
  return api().request<Paginated<SearchRun>>("/jobs/search-runs/", { query: { page } });
}

export function getSearchRun(id: string): Promise<SearchRun> {
  return api().request<SearchRun>(`/jobs/search-runs/${encodeURIComponent(id)}/`);
}
