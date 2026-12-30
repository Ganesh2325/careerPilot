// /api/v1/profile/ search profiles, companies, automation (backend/apps/preferences/api.py).
import type {
  AutomationPermission,
  AutomationScope,
  CompanyKind,
  CompanyPreference,
  CompanyPreferenceInput,
  Paginated,
  SearchProfile,
  SearchProfileInput,
} from "../types.ts";
import { api } from "./instance.ts";

export function listSearchProfiles(): Promise<Paginated<SearchProfile>> {
  return api().request<Paginated<SearchProfile>>("/profile/search-profiles/", { query: { page_size: 100 } });
}

export function getSearchProfile(id: string): Promise<SearchProfile> {
  return api().request<SearchProfile>(`/profile/search-profiles/${encodeURIComponent(id)}/`);
}

export function createSearchProfile(body: SearchProfileInput): Promise<SearchProfile> {
  return api().request<SearchProfile>("/profile/search-profiles/", { method: "POST", json: body });
}

export function updateSearchProfile(id: string, body: Partial<SearchProfileInput>): Promise<SearchProfile> {
  return api().request<SearchProfile>(`/profile/search-profiles/${encodeURIComponent(id)}/`, {
    method: "PATCH",
    json: body,
  });
}

export function deleteSearchProfile(id: string): Promise<void> {
  return api().request<void>(`/profile/search-profiles/${encodeURIComponent(id)}/`, { method: "DELETE" });
}

export function listCompanies(kind?: CompanyKind): Promise<Paginated<CompanyPreference>> {
  return api().request<Paginated<CompanyPreference>>("/profile/companies/", {
    query: { kind, page_size: 100 },
  });
}

export function addCompany(body: CompanyPreferenceInput): Promise<CompanyPreference> {
  return api().request<CompanyPreference>("/profile/companies/", { method: "POST", json: body });
}

export function deleteCompany(id: string): Promise<void> {
  return api().request<void>(`/profile/companies/${encodeURIComponent(id)}/`, { method: "DELETE" });
}

export function listAutomationPermissions(): Promise<AutomationPermission[]> {
  return api().request<AutomationPermission[]>("/profile/automation-permissions/");
}

export function setAutomationPermission(
  scope: AutomationScope,
  granted: boolean,
): Promise<AutomationPermission[]> {
  return api().request<AutomationPermission[]>("/profile/automation-permissions/", {
    method: "PUT",
    json: { scope, granted },
  });
}

export function disableAllAutomation(): Promise<AutomationPermission[]> {
  return api().request<AutomationPermission[]>("/profile/automation-permissions/disable-all/", {
    method: "POST",
  });
}
