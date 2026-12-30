// Keyword coverage display: percentages, ordering, gaps, and stuffing. Framework-free.
import type { Tone } from "./format.ts";
import type { CoveragePair, KeywordCoverage, KeywordCoverageEntry } from "./types.ts";

/** 0-1 fraction -> "67%". Values outside 0-1 are clamped; anything non-numeric is "—". */
export function formatCoverage(fraction: number | null | undefined): string {
  const percent = coveragePercent(fraction);
  return percent === null ? "—" : `${percent}%`;
}

export function coveragePercent(fraction: number | null | undefined): number | null {
  if (typeof fraction !== "number" || !Number.isFinite(fraction)) return null;
  return Math.round(Math.min(1, Math.max(0, fraction)) * 100);
}

/** "40% → 80% (+40 points)", "80% → 80% (no change)". */
export function coverageChangeLabel(pair: CoveragePair): string {
  const from = coveragePercent(pair.original);
  const to = coveragePercent(pair.tailored);
  if (from === null || to === null)
    return `${formatCoverage(pair.original)} → ${formatCoverage(pair.tailored)}`;
  const delta = to - from;
  const change = delta === 0 ? "no change" : `${delta > 0 ? "+" : "−"}${Math.abs(delta)} points`;
  return `${from}% → ${to}% (${change})`;
}

/**
 * Required keywords first, then preferred. Within each group, keywords missing from the tailored
 * resume come first (they need attention), then alphabetical. The input is not modified.
 */
export function sortKeywords(keywords: readonly KeywordCoverageEntry[]): KeywordCoverageEntry[] {
  const rank = (k: KeywordCoverageEntry) => (k.importance === "required" ? 0 : 1);
  return [...keywords].sort(
    (a, b) =>
      rank(a) - rank(b) ||
      Number(a.in_tailored) - Number(b.in_tailored) ||
      a.keyword.localeCompare(b.keyword, "en", { sensitivity: "base" }),
  );
}

/**
 * Gaps (job keywords not in the verified profile), trimmed and de-duplicated case-insensitively.
 * Required ones come first, then the server's order.
 */
export function gapList(coverage: Pick<KeywordCoverage, "gaps" | "keywords">): string[] {
  const importance = new Map(coverage.keywords.map((k) => [k.keyword.trim().toLowerCase(), k.importance]));
  const seen = new Set<string>();
  const unique: string[] = [];
  for (const raw of coverage.gaps) {
    const gap = raw.trim();
    const key = gap.toLowerCase();
    if (!gap || seen.has(key)) continue;
    seen.add(key);
    unique.push(gap);
  }
  const rank = (gap: string) => (importance.get(gap.toLowerCase()) === "required" ? 0 : 1);
  return unique
    .map((gap, index) => ({ gap, index }))
    .sort((a, b) => rank(a.gap) - rank(b.gap) || a.index - b.index)
    .map((g) => g.gap);
}

/** Text label for a yes/no cell, so the table never relies on an icon or color alone. */
export function presenceLabel(present: boolean): string {
  return present ? "Yes" : "No";
}

export function stuffingStatus(stuffing: KeywordCoverage["stuffing"]): { label: string; tone: Tone } {
  const times = `${stuffing.max_repeats} time${stuffing.max_repeats === 1 ? "" : "s"}`;
  return stuffing.passed
    ? { label: `No keyword stuffing (most repeated keyword appears ${times})`, tone: "success" }
    : { label: `Keyword stuffing detected (a keyword appears ${times})`, tone: "danger" };
}

export const IMPORTANCE_LABELS: Record<KeywordCoverageEntry["importance"], string> = {
  required: "Required",
  preferred: "Preferred",
};
