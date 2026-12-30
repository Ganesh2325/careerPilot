// Orchestrator settings form <-> AgentSettings. Ranges mirror the Phase 3/4 contract; the server
// stays the source of truth and its field errors are shown next to the same fields.
import { CURRENT_PHASE } from "./agent-format.ts";
import type { AgentDefinition, AgentSettings, JobSource } from "./types.ts";
import type { FieldErrors } from "./validation.ts";

export const SETTINGS_LIMITS = {
  max_jobs_per_run: { min: 1, max: 200 },
  min_match_score: { min: 0, max: 100 },
  max_shortlist: { min: 1, max: 50 },
  max_tailored_resumes: { min: 0, max: 10 },
  concurrency: { min: 1, max: 8 },
  daily_token_budget: { min: 0, max: Number.MAX_SAFE_INTEGER },
} as const;

export type NumericSettingKey = keyof typeof SETTINGS_LIMITS;

export const NUMERIC_SETTING_LABELS: Record<NumericSettingKey, string> = {
  max_jobs_per_run: "Jobs fetched per run",
  min_match_score: "Minimum match score",
  max_shortlist: "Shortlist size",
  max_tailored_resumes: "Tailored resumes per run",
  concurrency: "Parallel tasks",
  daily_token_budget: "Daily token budget",
};

/** Numbers are kept as the text the user typed so a half-typed value is not reformatted. */
export interface AgentSettingsForm {
  enabled_agents: string[];
  enabled_sources: string[];
  llm_explanations_enabled: boolean;
  max_jobs_per_run: string;
  min_match_score: string;
  max_shortlist: string;
  max_tailored_resumes: string;
  concurrency: string;
  daily_token_budget: string;
}

export function settingsToForm(settings: AgentSettings): AgentSettingsForm {
  return {
    enabled_agents: [...settings.enabled_agents],
    enabled_sources: [...settings.enabled_sources],
    llm_explanations_enabled: settings.llm_explanations_enabled,
    max_jobs_per_run: String(settings.max_jobs_per_run),
    min_match_score: String(settings.min_match_score),
    max_shortlist: String(settings.max_shortlist),
    max_tailored_resumes: String(settings.max_tailored_resumes),
    concurrency: String(settings.concurrency),
    daily_token_budget: String(settings.daily_token_budget),
  };
}

/** Agents up to the current phase that the server reports as enabled-capable can be switched; others are display-only. */
export function isAgentToggleable(agent: Pick<AgentDefinition, "phase" | "enabled">): boolean {
  return agent.enabled && agent.phase <= CURRENT_PHASE;
}

export function isSourceToggleable(source: Pick<JobSource, "available">): boolean {
  return source.available;
}

function integerError(raw: string, key: NumericSettingKey): string | undefined {
  const { min, max } = SETTINGS_LIMITS[key];
  const text = raw.trim();
  if (!text) return "Enter a number.";
  if (!/^\d+$/.test(text)) return "Enter a whole number.";
  const value = Number(text);
  if (!Number.isSafeInteger(value)) return "That number is too large.";
  if (value < min || value > max)
    return max === Number.MAX_SAFE_INTEGER
      ? `Enter ${min} or more.`
      : `Enter a number from ${min} to ${max}.`;
  return undefined;
}

export interface SettingsValidation {
  errors: FieldErrors;
  value: AgentSettings | null;
}

/**
 * Validate the form and build the PUT body. Unknown agent or source names (for example one
 * that was removed on the server) are dropped rather than sent back.
 */
export function validateAgentSettings(
  form: AgentSettingsForm,
  known: { agents?: readonly string[]; sources?: readonly string[] } = {},
): SettingsValidation {
  const errors: FieldErrors = {};
  for (const key of Object.keys(SETTINGS_LIMITS) as NumericSettingKey[]) {
    errors[key] = integerError(form[key], key);
  }
  const agents = known.agents
    ? form.enabled_agents.filter((a) => known.agents?.includes(a))
    : form.enabled_agents;
  const sources = known.sources
    ? form.enabled_sources.filter((s) => known.sources?.includes(s))
    : form.enabled_sources;
  if (Object.values(errors).some(Boolean)) return { errors, value: null };
  return {
    errors,
    value: {
      enabled_agents: [...new Set(agents)],
      enabled_sources: [...new Set(sources)],
      llm_explanations_enabled: form.llm_explanations_enabled,
      max_jobs_per_run: Number(form.max_jobs_per_run),
      min_match_score: Number(form.min_match_score),
      max_shortlist: Number(form.max_shortlist),
      max_tailored_resumes: Number(form.max_tailored_resumes),
      concurrency: Number(form.concurrency),
      daily_token_budget: Number(form.daily_token_budget),
    },
  };
}

export function toggleName(list: readonly string[], name: string, on: boolean): string[] {
  const without = list.filter((n) => n !== name);
  return on ? [...without, name] : without;
}
