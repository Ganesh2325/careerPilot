"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import * as account from "@/lib/api/account";
import * as auth from "@/lib/api/auth";
import { queryKeys } from "@/lib/query-keys";
import type { ConsentPurpose } from "@/lib/types";

export function useMe() {
  return useQuery({ queryKey: queryKeys.me, queryFn: auth.getMe });
}

export function useUpdateMe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: auth.updateMe,
    onSuccess: (user) => qc.setQueryData(queryKeys.me, user),
  });
}

export function useResendVerification() {
  return useMutation({ mutationFn: auth.resendVerification });
}

export function useConsents() {
  return useQuery({ queryKey: queryKeys.consents, queryFn: account.listConsents });
}

export function useSetConsent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ purpose, granted }: { purpose: ConsentPurpose; granted: boolean }) =>
      account.setConsent(purpose, granted),
    onSuccess: (records) => {
      qc.setQueryData(queryKeys.consents, records);
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

export function useExports() {
  return useQuery({
    queryKey: queryKeys.exports,
    queryFn: account.listExports,
    // Poll while an export is being prepared.
    refetchInterval: (query) => (query.state.data?.some((e) => e.status === "pending") ? 3000 : false),
  });
}

export function useRequestExport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: account.requestExport,
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.exports }),
  });
}

export function useAuditLog(page: number) {
  return useQuery({ queryKey: queryKeys.auditLog(page), queryFn: () => account.listAuditLog(page) });
}
