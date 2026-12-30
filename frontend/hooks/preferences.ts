"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import * as prefs from "@/lib/api/preferences";
import { queryKeys } from "@/lib/query-keys";
import type { AutomationScope, CompanyKind, SearchProfileInput } from "@/lib/types";

export function useSearchProfiles() {
  return useQuery({ queryKey: queryKeys.searchProfiles, queryFn: prefs.listSearchProfiles });
}

export const SAVE_SEARCH_PROFILE_KEY = ["save-search-profile"] as const;

export function useSaveSearchProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationKey: SAVE_SEARCH_PROFILE_KEY,
    mutationFn: ({ id, input }: { id?: string; input: SearchProfileInput }) =>
      id ? prefs.updateSearchProfile(id, input) : prefs.createSearchProfile(input),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.searchProfiles });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export function useDeleteSearchProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: prefs.deleteSearchProfile,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.searchProfiles });
      // Company preferences scoped to the profile are deleted with it.
      void qc.invalidateQueries({ queryKey: queryKeys.companies() });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export function useCompanies(kind?: CompanyKind) {
  return useQuery({ queryKey: queryKeys.companies(kind), queryFn: () => prefs.listCompanies(kind) });
}

export function useAddCompany() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: prefs.addCompany,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.companies() });
      // Excluded companies change the excluded_company flag on jobs.
      void qc.invalidateQueries({ queryKey: queryKeys.jobs });
    },
  });
}

export function useDeleteCompany() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: prefs.deleteCompany,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: queryKeys.companies() });
      void qc.invalidateQueries({ queryKey: queryKeys.jobs });
    },
  });
}

export function useAutomationPermissions() {
  return useQuery({ queryKey: queryKeys.automation, queryFn: prefs.listAutomationPermissions });
}

export function useSetAutomationPermission() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ scope, granted }: { scope: AutomationScope; granted: boolean }) =>
      prefs.setAutomationPermission(scope, granted),
    onSuccess: (data) => qc.setQueryData(queryKeys.automation, data),
  });
}

export function useDisableAllAutomation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: prefs.disableAllAutomation,
    onSuccess: (data) => qc.setQueryData(queryKeys.automation, data),
  });
}
