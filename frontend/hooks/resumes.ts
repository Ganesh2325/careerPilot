"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import * as resumes from "@/lib/api/resumes";
import { isExtractionTerminal } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";

export const EXTRACTION_POLL_MS = 1500;

export function useResumes() {
  return useQuery({
    queryKey: queryKeys.resumes,
    queryFn: resumes.listResumes,
    refetchInterval: (query) =>
      query.state.data?.some(
        (r) => r.latest_version && !isExtractionTerminal(r.latest_version.extraction_status),
      )
        ? 3000
        : false,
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
 * stops when it completes or fails, and when the component using it unmounts.
 */
export function useResumeVersion(id: string | null) {
  return useQuery({
    queryKey: queryKeys.resumeVersion(id ?? ""),
    queryFn: () => resumes.getResumeVersion(id ?? ""),
    enabled: Boolean(id),
    refetchInterval: (query) => {
      const status = query.state.data?.extraction_status;
      return status && isExtractionTerminal(status) ? false : EXTRACTION_POLL_MS;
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
