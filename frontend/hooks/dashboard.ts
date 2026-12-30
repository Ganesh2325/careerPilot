"use client";

import { useQuery } from "@tanstack/react-query";

import { getDashboardSummary } from "@/lib/api/dashboard";
import { queryKeys } from "@/lib/query-keys";

export function useDashboard() {
  return useQuery({ queryKey: queryKeys.dashboard, queryFn: getDashboardSummary });
}
