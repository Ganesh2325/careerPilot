// /api/v1/account/* (backend/apps/accounts/api.py, backend/apps/audit/api.py).
import type { AuditLogEntry, ConsentPurpose, ConsentRecord, DataExport, Paginated } from "../types.ts";
import type { DownloadResult } from "./client.ts";
import { api } from "./instance.ts";

export function listConsents(): Promise<ConsentRecord[]> {
  return api().request<ConsentRecord[]>("/account/consents/");
}

export function setConsent(purpose: ConsentPurpose, granted: boolean): Promise<ConsentRecord[]> {
  return api().request<ConsentRecord[]>("/account/consents/", { method: "POST", json: { purpose, granted } });
}

export function listExports(): Promise<DataExport[]> {
  return api().request<DataExport[]>("/account/exports/");
}

export function requestExport(): Promise<DataExport> {
  return api().request<DataExport>("/account/exports/", { method: "POST" });
}

export function downloadExport(id: string): Promise<DownloadResult> {
  return api().download(`/account/exports/${encodeURIComponent(id)}/download/`);
}

export async function deleteAccount(password: string): Promise<void> {
  await api().request<void>("/account/delete/", { method: "POST", json: { password } });
  api().tokenStore.clear();
}

export function listAuditLog(page = 1): Promise<Paginated<AuditLogEntry>> {
  return api().request<Paginated<AuditLogEntry>>("/account/audit-log/", { query: { page } });
}
