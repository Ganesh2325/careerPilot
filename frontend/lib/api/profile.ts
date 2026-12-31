// /api/v1/profile/ facts, onboarding, versions (backend/apps/profiles/api.py).
import type {
  CandidateProfile,
  CandidateProfileUpdate,
  Fact,
  FactReviewResult,
  FactStatus,
  FactType,
  Paginated,
  ProfileVersion,
} from "../types.ts";
import type { MissingByStep } from "../onboarding.ts";
import { api } from "./instance.ts";

export function getProfile(): Promise<CandidateProfile> {
  return api().request<CandidateProfile>("/profile/");
}

export function updateProfile(body: CandidateProfileUpdate): Promise<CandidateProfile> {
  return api().request<CandidateProfile>("/profile/", { method: "PATCH", json: body });
}

export function saveOnboarding(body: { step?: number; completed?: boolean }): Promise<CandidateProfile> {
  return api().request<CandidateProfile>("/profile/onboarding/", { method: "PATCH", json: body });
}

export interface FactFilters {
  status?: FactStatus;
  fact_type?: FactType;
  page?: number;
  page_size?: number;
}

export function listFacts(filters: FactFilters = {}): Promise<Paginated<Fact>> {
  return api().request<Paginated<Fact>>("/profile/facts/", { query: { ...filters } });
}

/** Every fact, following pagination (max page size 100, capped at maxPages). */
export async function listAllFacts(
  filters: Omit<FactFilters, "page" | "page_size"> = {},
  maxPages = 10,
): Promise<Fact[]> {
  const facts: Fact[] = [];
  for (let page = 1; page <= maxPages; page += 1) {
    const result = await listFacts({ ...filters, page, page_size: 100 });
    facts.push(...result.results);
    if (!result.next) break;
  }
  return facts;
}

export function createFact(fact_type: FactType, payload: Record<string, unknown>): Promise<Fact> {
  return api().request<Fact>("/profile/facts/", { method: "POST", json: { fact_type, payload } });
}

export function getFact(id: string): Promise<Fact> {
  return api().request<Fact>(`/profile/facts/${encodeURIComponent(id)}/`);
}

export function updateFact(id: string, payload: Record<string, unknown>): Promise<Fact> {
  return api().request<Fact>(`/profile/facts/${encodeURIComponent(id)}/`, {
    method: "PATCH",
    json: { payload },
  });
}

export function deleteFact(id: string): Promise<void> {
  return api().request<void>(`/profile/facts/${encodeURIComponent(id)}/`, { method: "DELETE" });
}

export function reviewFacts(body: { verify?: string[]; reject?: string[] }): Promise<FactReviewResult> {
  return api().request<FactReviewResult>("/profile/facts/review/", {
    method: "POST",
    json: { verify: body.verify ?? [], reject: body.reject ?? [] },
  });
}

export function getOnboardingStatus(): Promise<{ missing: MissingByStep }> {
  return api().request<{ missing: MissingByStep }>("/profile/onboarding/");
}

export function listProfileVersions(page = 1): Promise<Paginated<ProfileVersion>> {
  return api().request<Paginated<ProfileVersion>>("/profile/versions/", { query: { page } });
}
