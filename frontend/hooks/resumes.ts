"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";

import * as resumes from "@/lib/api/resumes";
import { generationPollInterval, isVersionAnalyzing } from "@/lib/generation";
import { queryKeys } from "@/lib/query-keys";
import type { GenerationListQuery, ResumeGeneration, TailorInput } from "@/lib/types";

export const EXTRACTION_POLL_MS = 1500;

export function useResumes() {
  return useQuery({
    queryKey: queryKeys.resumes,
    queryFn: resumes.listResumes,
    refetchInterval: (query) =>
      query.state.data?.some((r) => isVersionAnalyzing(r.latest_version)) ? 3000 : false,
  });
}

export function useResume(id: string | null) {
  return useQuery({
    queryKey: queryKeys.resume(id ?? ""),
    queryFn: () => resumes.getResume(id ?? ""),
    enabled: Boolean(id),
  });
}

/**
 * Version detail. While extraction is pending or processing it polls every 1.5 s; polling
 * stops when it completes or fails, and when the component using it unmounts. Tailored
 * versions are never analyzed, so they are never polled.
 */
export function useResumeVersion(id: string | null) {
  return useQuery({
    queryKey: queryKeys.resumeVersion(id ?? ""),
    queryFn: () => resumes.getResumeVersion(id ?? ""),
    enabled: Boolean(id),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data && isVersionAnalyzing(data) ? EXTRACTION_POLL_MS : false;
    },
  });
}

export function useUploadResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, resumeId }: { file: File; resumeId?: string }) =>
      resumes.uploadResume(file, file.name, resumeId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.resumes });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export function useUpdateResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: { title?: string; is_master?: boolean } }) =>
      resumes.updateResume(id, body),
    onSuccess: (detail) => {
      qc.setQueryData(queryKeys.resume(detail.id), detail);
      void qc.invalidateQueries({ queryKey: queryKeys.resumes });
    },
  });
}

export function useDeleteResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, permanent }: { id: string; permanent: boolean }) =>
      resumes.deleteResume(id, permanent),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.resumes });
      void qc.invalidateQueries({ queryKey: queryKeys.facts });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export function useReextract() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: resumes.reextractResumeVersion,
    onSuccess: (version) => {
      void qc.invalidateQueries({ queryKey: queryKeys.resumeVersion(version.id) });
      void qc.invalidateQueries({ queryKey: queryKeys.resumes });
    },
  });
}

// ----------------------------------------------------------------------------- tailoring: tailoring

/** The master resume built from verified facts; 422 `no_verified_facts` is an empty state. */
export function useMasterDocument() {
  return useQuery({ queryKey: queryKeys.masterDocument, queryFn: resumes.getMasterDocument });
}

export function useGenerations(query: GenerationListQuery, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: queryKeys.generationList(query),
    queryFn: () => resumes.listGenerations(query),
    placeholderData: keepPreviousData,
    enabled: options.enabled ?? true,
  });
}

/** Generation detail. Polls every 1.5 s while pending or running; stops at a terminal status or on unmount. */
export function useGeneration(id: string) {
  return useQuery({
    queryKey: queryKeys.generation(id),
    queryFn: () => resumes.getGeneration(id),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data ? generationPollInterval(data.status) : false;
    },
  });
}

/** A generation changed: store the new detail and refresh every list that summarizes generations. */
function onGenerationChanged(qc: QueryClient, generation: ResumeGeneration): void {
  qc.setQueryData(queryKeys.generation(generation.id), generation);
  void qc.invalidateQueries({ queryKey: queryKeys.generationLists });
}

/** POST tailor/. Refreshes the generation lists, including the job's own list (job_id filter). */
export function useTailorResume() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: TailorInput) => resumes.tailorResume(input),
    onSuccess: (generation) => {
      onGenerationChanged(qc, generation);
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export type ChangeAction = "revert" | "restore";

export function useChangeAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, changeId, action }: { id: string; changeId: string; action: ChangeAction }) =>
      action === "revert" ? resumes.revertChange(id, changeId) : resumes.restoreChange(id, changeId),
    onSuccess: (generation) => onGenerationChanged(qc, generation),
  });
}

/** Accept: the saved version appears in the resumes list, so refresh it and the dashboard too. */
export function useAcceptGeneration() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => resumes.acceptGeneration(id),
    onSuccess: (generation) => {
      onGenerationChanged(qc, generation);
      void qc.invalidateQueries({ queryKey: queryKeys.resumes, exact: true });
      void qc.invalidateQueries({ queryKey: [...queryKeys.resumes, "detail"] });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export function useDeleteGeneration() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => resumes.deleteGeneration(id),
    onSuccess: (_data, id) => {
      qc.removeQueries({ queryKey: queryKeys.generation(id), exact: true });
      void qc.invalidateQueries({ queryKey: queryKeys.generationLists });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}
