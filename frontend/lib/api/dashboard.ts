// /api/v1/dashboard/summary/ (backend/apps/dashboard/services.py).
import type { DashboardSummary } from "../types.ts";
import { api } from "./instance.ts";

export function getDashboardSummary(): Promise<DashboardSummary> {
  return api().request<DashboardSummary>("/dashboard/summary/");
}
