// Match score and category display. Scores are 0-100 integers computed by the backend; nothing
// here re-scores or rounds a value into a better category.
import type { Tone } from "./format.ts";
import type { Confidence, MatchCategory, MatchReport, NarrativeSource } from "./types.ts";

export const CATEGORY_LABELS: Record<MatchCategory, string> = {
  strong: "Strong match",
  good: "Good match",
  partial: "Partial match",
  poor: "Poor match",
  eligibility_unclear: "Eligibility unclear",
};

export const CATEGORY_SHORT_LABELS: Record<MatchCategory, string> = {
  strong: "Strong",
  good: "Good",
  partial: "Partial",
  poor: "Poor",
  eligibility_unclear: "Eligibility unclear",
};

const CATEGORY_TONES: Record<MatchCategory, Tone> = {
  strong: "success",
  good: "info",
  partial: "warning",
  poor: "danger",
  eligibility_unclear: "neutral",
};

/** Unknown categories from a newer backend fall back to a neutral label instead of crashing. */
export function categoryLabel(category: string, short = false): string {
  const labels: Record<string, string> = short ? CATEGORY_SHORT_LABELS : CATEGORY_LABELS;
  return labels[category] ?? "Not categorized";
}

export function categoryTone(category: string): Tone {
  return (CATEGORY_TONES as Record<string, Tone>)[category] ?? "neutral";
}

/** Clamp to 0-100 and round; null for anything that is not a finite number. */
export function normalizeScore(score: number | null | undefined): number | null {
  if (typeof score !== "number" || !Number.isFinite(score)) return null;
  return Math.round(Math.min(100, Math.max(0, score)));
}

/** "82/100", or "—" when the score is missing. */
export function formatScore(score: number | null | undefined): string {
  const value = normalizeScore(score);
  return value === null ? "—" : `${value}/100`;
}

/** Bar/ring color by score band (display only; the category comes from the server). */
export function scoreTone(score: number | null | undefined): Tone {
  const value = normalizeScore(score);
  if (value === null) return "neutral";
  if (value >= 80) return "success";
  if (value >= 60) return "info";
  if (value >= 40) return "warning";
  return "danger";
}

export const CONFIDENCE_LABELS: Record<Confidence, string> = {
  high: "High confidence",
  medium: "Medium confidence",
  low: "Low confidence",
};

export function confidenceLabel(confidence: string): string {
  return (CONFIDENCE_LABELS as Record<string, string>)[confidence] ?? "Confidence unknown";
}

export function explanationSourceLabel(source: NarrativeSource | string): string {
  return source === "llm" ? "AI explanation" : "Rule-based explanation";
}

export function narrativeSourceLabel(source: NarrativeSource | string): string {
  return source === "llm" ? "Written by AI" : "Rule-based summary";
}

/**
 * The contract does not fix the unit of component weights and scores. Decide it per report:
 * when every value is at most 1 they are fractions, otherwise they are already 0-100.
 */
export function componentScale(values: readonly number[]): 1 | 100 {
  const finite = values.filter((v) => Number.isFinite(v));
  return finite.length > 0 && finite.every((v) => v >= 0 && v <= 1) ? 1 : 100;
}

/** Value on the given scale -> 0-100 integer for a bar or a percentage label. */
export function toPercent(value: number, scale: 1 | 100): number {
  if (!Number.isFinite(value)) return 0;
  return Math.round(Math.min(100, Math.max(0, (value / scale) * 100)));
}

export const EXPERIENCE_FIT_LABELS: Record<MatchReport["experience"]["fit"], string> = {
  meets: "Meets the requirement",
  below: "Below the requirement",
  above: "Above the stated range",
  unknown: "Not enough information",
};

export function fitLabel(fit: boolean | null): { label: string; tone: Tone } {
  if (fit === true) return { label: "Fits", tone: "success" };
  if (fit === false) return { label: "Does not fit", tone: "danger" };
  return { label: "Unknown", tone: "neutral" };
}

export const MIN_SCORE_OPTIONS = [40, 50, 60, 70, 80] as const;
