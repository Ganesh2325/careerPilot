// Every TanStack Query key in one place so invalidation stays consistent.
import type { CompanyKind } from "./types.ts";

export const queryKeys = {
  me: ["auth", "me"] as const,
  dashboard: ["dashboard", "summary"] as const,
  consents: ["account", "consents"] as const,
  exports: ["account", "exports"] as const,
  auditLog: (page: number) => ["account", "audit-log", page] as const,
  profile: ["profile"] as const,
  facts: ["profile", "facts"] as const,
  profileVersions: ["profile", "versions"] as const,
  searchProfiles: ["profile", "search-profiles"] as const,
  companies: (kind?: CompanyKind) =>
    kind ? (["profile", "companies", kind] as const) : (["profile", "companies"] as const),
  automation: ["profile", "automation-permissions"] as const,
  resumes: ["resumes"] as const,
  resume: (id: string) => ["resumes", "detail", id] as const,
  resumeVersion: (id: string) => ["resumes", "version", id] as const,
  jobs: ["jobs"] as const,
  jobList: (query: Record<string, unknown>) => ["jobs", "list", query] as const,
  job: (id: string) => ["jobs", "detail", id] as const,
  jobSources: ["jobs", "sources"] as const,
  boardSubscriptions: ["jobs", "board-subscriptions"] as const,
  searchRuns: ["jobs", "search-runs"] as const,
  searchRun: (id: string) => ["jobs", "search-runs", id] as const,
};
