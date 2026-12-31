// Search-profile form helpers. Rules mirror backend/apps/preferences/api.py.
import type { SearchProfile, SearchProfileInput } from "./types.ts";
import { currencyError, type FieldErrors } from "./validation.ts";

export function emptySearchProfile(): SearchProfileInput {
  return {
    name: "",
    is_default: false,
    is_active: true,
    target_titles: [],
    alternative_titles: [],
    locations: [],
    countries: [],
    work_modes: [],
    employment_types: [],
    experience_levels: [],
    industries: [],
    company_categories: [],
    required_skills: [],
    optional_skills: [],
    excluded_technologies: [],
    salary_currency: "",
    min_salary: null,
    preferred_salary: null,
    posting_freshness_days: null,
    max_applications_per_run: 10,
    notice_period_days: null,
    work_authorization: "",
    requires_sponsorship: null,
    schedule_preference: "",
  };
}

/** Copy only writable fields from a stored profile. */
export function toSearchProfileInput(profile: SearchProfile): SearchProfileInput {
  const { id: _id, created_at: _created, updated_at: _updated, ...input } = profile;
  return { ...emptySearchProfile(), ...input };
}

const LIST_LIMITS: Partial<Record<keyof SearchProfileInput, { items: number; length: number }>> = {
  target_titles: { items: 30, length: 100 },
  alternative_titles: { items: 30, length: 100 },
  locations: { items: 30, length: 100 },
  countries: { items: 20, length: 60 },
  industries: { items: 30, length: 100 },
  company_categories: { items: 30, length: 100 },
  required_skills: { items: 50, length: 80 },
  optional_skills: { items: 50, length: 80 },
  excluded_technologies: { items: 50, length: 80 },
};

export type EditorSections = "all" | "preferences" | "industries";

const REQUIRED_PREFERENCES = [
  ["locations", "Add at least one location."],
  ["work_modes", "Choose at least one work mode."],
  ["employment_types", "Choose at least one employment type."],
  ["experience_levels", "Choose at least one experience level."],
  ["required_skills", "Add at least one required skill."],
] as const;

export function validateSearchProfile(
  input: SearchProfileInput,
  sections: EditorSections = "all",
): FieldErrors {
  const errors: FieldErrors = {};
  const name = input.name.trim();
  if (!name) errors.name = "Give this search profile a name.";
  else if (name.length > 80) errors.name = "Name must be at most 80 characters.";
  if (input.target_titles.length === 0) errors.target_titles = "Add at least one target title.";
  if (sections !== "industries") {
    for (const [key, message] of REQUIRED_PREFERENCES) {
      if (input[key].length === 0) errors[key] = message;
    }
  }
  if (sections !== "preferences" && input.industries.length === 0) {
    errors.industries = "Add at least one industry.";
  }
  for (const [key, limit] of Object.entries(LIST_LIMITS) as Array<
    [keyof SearchProfileInput, { items: number; length: number }]
  >) {
    const value = input[key];
    if (!Array.isArray(value)) continue;
    if (value.length > limit.items) errors[key] = `Use at most ${limit.items} items.`;
    else if (value.some((item) => typeof item === "string" && item.length > limit.length)) {
      errors[key] = `Each item must be at most ${limit.length} characters.`;
    }
  }
  const currency = currencyError(input.salary_currency);
  if (currency) errors.salary_currency = currency;
  if (input.min_salary !== null && input.min_salary < 0) errors.min_salary = "Salary cannot be negative.";
  if (input.preferred_salary !== null && input.preferred_salary < 0)
    errors.preferred_salary = "Salary cannot be negative.";
  if (
    input.min_salary !== null &&
    input.preferred_salary !== null &&
    input.min_salary > input.preferred_salary
  ) {
    errors.preferred_salary = "Preferred salary must be at least the minimum salary.";
  }
  if ((input.min_salary !== null || input.preferred_salary !== null) && !input.salary_currency) {
    errors.salary_currency = "Add a currency for the salary.";
  }
  if (
    input.posting_freshness_days !== null &&
    (input.posting_freshness_days < 1 || input.posting_freshness_days > 90)
  ) {
    errors.posting_freshness_days = "Use 1 to 90 days.";
  }
  if (input.max_applications_per_run < 1 || input.max_applications_per_run > 50) {
    errors.max_applications_per_run = "Use 1 to 50.";
  }
  if (input.notice_period_days !== null && input.notice_period_days < 0) {
    errors.notice_period_days = "Notice period cannot be negative.";
  }
  return errors;
}
