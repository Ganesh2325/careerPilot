"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";

import * as jobs from "@/lib/api/jobs";
import { isSearchRunTerminal } from "@/lib/format";
import { jobListQuery, type JobFilters } from "@/lib/job-filters";
import { queryKeys } from "@/lib/query-keys";
import type { BoardSubscriptionInput, JobDetail, JobSearchInput, ManualJobInput } from "@/lib/types";

export const SEARCH_RUN_POLL_MS = 2000;

export function useJobs(filters: JobFilters) {
  const query = jobListQuery(filters);
  return useQuery({
    queryKey: queryKeys.jobList(query),
    queryFn: () => jobs.listJobs(query),
    placeholderData: keepPreviousData,
  });
}

export function useJob(id: string) {
  return useQuery({ queryKey: queryKeys.job(id), queryFn: () => jobs.getJob(id) });
}

/** Match report; a 404 with code `no_match` means "not evaluated yet" (4xx is never retried). */
export function useJobMatch(id: string) {
  return useQuery({ queryKey: queryKeys.jobMatch(id), queryFn: () => jobs.getJobMatch(id) });
}

function onJobChanged(qc: QueryClient, job: JobDetail) {
  qc.setQueryData(queryKeys.job(job.id), job);
  void qc.invalidateQueries({ queryKey: [...queryKeys.jobs, "list"] });
  void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
}

export type JobAction =
  | { type: "save" }
  | { type: "unsave" }
  | { type: "reject"; reason?: string }
  | { type: "restore" }
  | { type: "verify" };

export function useJobAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: JobAction }) => {
      switch (action.type) {
        case "save":
          return jobs.saveJob(id);
        case "unsave":
          return jobs.unsaveJob(id);
        case "reject":
          return jobs.rejectJob(id, action.reason);
        case "restore":
          return jobs.restoreJob(id);
        case "verify":
          return jobs.verifyJob(id);
      }
    },
    onSuccess: (job) => onJobChanged(qc, job),
  });
}

export function useResolveDuplicate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      otherId,
      decision,
    }: {
      id: string;
      otherId: string;
      decision: "duplicate" | "not_duplicate";
    }) => jobs.resolveDuplicate(id, otherId, decision),
    onSuccess: (job, vars) => {
      onJobChanged(qc, job);
      void qc.invalidateQueries({ queryKey: queryKeys.job(vars.otherId) });
    },
  });
}

export function useCreateManualJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: ManualJobInput) => jobs.createManualJob(input),
    onSuccess: (job) => onJobChanged(qc, job),
  });
}

export function useImportJobUrl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (url: string) => jobs.importJobFromUrl(url),
    onSuccess: (job) => onJobChanged(qc, job),
  });
}

export function useJobSources() {
  return useQuery({ queryKey: queryKeys.jobSources, queryFn: jobs.listJobSources, staleTime: 5 * 60_000 });
}

export function useBoardSubscriptions() {
  return useQuery({ queryKey: queryKeys.boardSubscriptions, queryFn: jobs.listBoardSubscriptions });
}

export function useAddBoardSubscription() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: BoardSubscriptionInput) => jobs.addBoardSubscription(input),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.boardSubscriptions }),
  });
}

export function useDeleteBoardSubscription() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => jobs.deleteBoardSubscription(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.boardSubscriptions }),
  });
}

export function useStartJobSearch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: JobSearchInput) => jobs.startJobSearch(input),
    onSuccess: (run) => {
      qc.setQueryData(queryKeys.searchRun(run.id), run);
      void qc.invalidateQueries({ queryKey: queryKeys.searchRuns, exact: true });
    },
  });
}

/** Polls a run every 2 s until it reaches a terminal status; stops on unmount. */
export function useSearchRun(id: string | null) {
  return useQuery({
    queryKey: queryKeys.searchRun(id ?? ""),
    queryFn: () => jobs.getSearchRun(id ?? ""),
    enabled: Boolean(id),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && isSearchRunTerminal(status) ? false : SEARCH_RUN_POLL_MS;
    },
  });
}

export function useSearchRuns() {
  return useQuery({ queryKey: queryKeys.searchRuns, queryFn: () => jobs.listSearchRuns(1) });
}
