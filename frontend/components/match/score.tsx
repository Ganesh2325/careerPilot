import { cn } from "@/lib/cn";
import { formatDateTime, type Tone } from "@/lib/format";
import { categoryLabel, categoryTone, formatScore, normalizeScore, scoreTone } from "@/lib/match";
import type { JobMatchSummary } from "@/lib/types";

import { Badge } from "../ui/badge";

const STROKES: Record<Tone, string> = {
  neutral: "stroke-muted-foreground",
  info: "stroke-info",
  success: "stroke-success",
  warning: "stroke-warning",
  danger: "stroke-danger",
};

const FILLS: Record<Tone, string> = {
  neutral: "bg-muted-foreground",
  info: "bg-info",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
};

export function CategoryBadge({ category, short = false }: { category: string; short?: boolean }) {
  return <Badge tone={categoryTone(category)}>{categoryLabel(category, short)}</Badge>;
}

/** Circular score (0-100) with the number in the middle. */
export function ScoreRing({ score, size = 56 }: { score: number; size?: number }) {
  const value = normalizeScore(score) ?? 0;
  const radius = 15.9155; // circumference 100
  return (
    <div
      role="img"
      aria-label={`Match score ${formatScore(score)}`}
      className="relative inline-flex shrink-0 items-center justify-center"
      style={{ width: size, height: size }}
    >
      <svg viewBox="0 0 36 36" className="h-full w-full -rotate-90" aria-hidden="true">
        <circle cx="18" cy="18" r={radius} fill="none" strokeWidth="3.2" className="stroke-muted" />
        <circle
          cx="18"
          cy="18"
          r={radius}
          fill="none"
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeDasharray={`${value} ${100 - value}`}
          className={STROKES[scoreTone(score)]}
        />
      </svg>
      <span aria-hidden="true" className="absolute text-sm font-semibold tabular-nums">
        {normalizeScore(score) ?? "—"}
      </span>
    </div>
  );
}

/** Horizontal bar for a 0-100 value, labelled for screen readers. */
export function ScoreBar({
  percent,
  label,
  tone,
  className,
}: {
  percent: number;
  label: string;
  tone?: Tone;
  className?: string;
}) {
  const value = Math.min(100, Math.max(0, Math.round(percent)));
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      className={cn("h-2 w-full overflow-hidden rounded-full bg-muted", className)}
    >
      <div
        className={cn("h-full rounded-full", FILLS[tone ?? scoreTone(value)])}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

/** Score and category on a job card, or a neutral "not evaluated" note. */
export function MatchSummary({ match }: { match: JobMatchSummary | null | undefined }) {
  if (!match) {
    return (
      <div className="rounded-lg border border-dashed border-border px-3 py-1.5 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">Match score</span> · Not evaluated yet
      </div>
    );
  }
  return (
    <div className="flex items-center gap-2" title={`Evaluated ${formatDateTime(match.computed_at)}`}>
      <span className="rounded-lg border border-border px-2 py-1 text-sm font-semibold tabular-nums">
        <span className="sr-only">Match score </span>
        {formatScore(match.score)}
      </span>
      <CategoryBadge category={match.category} short />
    </div>
  );
}
