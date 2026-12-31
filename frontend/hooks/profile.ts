"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import * as profile from "@/lib/api/profile";
import { queryKeys } from "@/lib/query-keys";
import type { FactType } from "@/lib/types";

/** Facts feed the dashboard counts, the profile version and the master resume; refresh them together. */
export function invalidateFactData(qc: QueryClient): Promise<void> {
  return Promise.all([
    qc.invalidateQueries({ queryKey: queryKeys.masterDocument }),
    qc.invalidateQueries({ queryKey: queryKeys.facts }),
    qc.invalidateQueries({ queryKey: queryKeys.profileVersions }),
    qc.invalidateQueries({ queryKey: queryKeys.profile, exact: true }),
    qc.invalidateQueries({ queryKey: queryKeys.dashboard }),
  ]).then(() => undefined);
}

export function useProfile() {
  return useQuery({ queryKey: queryKeys.profile, queryFn: profile.getProfile });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: profile.updateProfile,
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.profile, data);
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
      // Contact details and the page limit are part of the master resume.
      void qc.invalidateQueries({ queryKey: queryKeys.masterDocument });
    },
  });
}

export function useSaveOnboarding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: profile.saveOnboarding,
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.profile, data);
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
      // Contact details and the page limit are part of the master resume.
      void qc.invalidateQueries({ queryKey: queryKeys.masterDocument });
    },
  });
}

/** Re-checked every 2 s while the wizard is open, so Continue unlocks as soon as a step is filled in. */
export function useOnboardingStatus() {
  return useQuery({
    queryKey: queryKeys.onboardingStatus,
    queryFn: profile.getOnboardingStatus,
    refetchInterval: 2000,
    staleTime: 0,
  });
}

export function useFacts() {
  return useQuery({ queryKey: queryKeys.facts, queryFn: () => profile.listAllFacts() });
}

export function useCreateFact() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ factType, payload }: { factType: FactType; payload: Record<string, unknown> }) =>
      profile.createFact(factType, payload),
    onSuccess: () => invalidateFactData(qc),
  });
}

export function useUpdateFact() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Record<string, unknown> }) =>
      profile.updateFact(id, payload),
    onSuccess: () => invalidateFactData(qc),
  });
}

export function useDeleteFact() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: profile.deleteFact, onSuccess: () => invalidateFactData(qc) });
}

export function useReviewFacts() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: profile.reviewFacts, onSuccess: () => invalidateFactData(qc) });
}

export function useProfileVersions() {
  return useQuery({ queryKey: queryKeys.profileVersions, queryFn: () => profile.listProfileVersions(1) });
}
