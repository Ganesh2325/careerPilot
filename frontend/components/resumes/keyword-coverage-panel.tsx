import Link from "next/link";

import { cn } from "@/lib/cn";
import {
  coverageChangeLabel,
  coveragePercent,
  gapList,
  IMPORTANCE_LABELS,
  presenceLabel,
  sortKeywords,
  stuffingStatus,
} from "@/lib/keyword-coverage";
import type { CoveragePair, KeywordCoverage } from "@/lib/types";

import { ScoreBar } from "../match/score";
import { Badge } from "../ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Icon } from "../ui/icons";

export const GAPS_NOTICE =
  "These skills appear in the job but not in your verified profile. They were not added. Add one to your profile only if it is true.";

/** "✓ Yes" / "✗ No": the text carries the meaning; the mark is decorative. */
function Presence({ present }: { present: boolean }) {
  return (
    <span
      className={cn("inline-flex items-center gap-1", present ? "text-success" : "text-muted-foreground")}
    >
      <span aria-hidden="true">{present ? "✓" : "✗"}</span>
      {presenceLabel(present)}
    </span>
  );
}

function CoverageBars({ label, pair }: { label: string; pair: CoveragePair }) {
  return (
    <div className="grid gap-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span className="font-medium">{label}</span>
        <span className="text-muted-foreground tabular-nums">{coverageChangeLabel(pair)}</span>
      </div>
      <div className="grid grid-cols-[4.5rem_minmax(0,1fr)] items-center gap-x-3 gap-y-1 text-xs">
        <span className="text-muted-foreground">Original</span>
        <ScoreBar
          percent={coveragePercent(pair.original) ?? 0}
          label={`${label}, original: ${coveragePercent(pair.original) ?? 0}%`}
          tone="neutral"
        />
        <span className="text-muted-foreground">Tailored</span>
        <ScoreBar
          percent={coveragePercent(pair.tailored) ?? 0}
          label={`${label}, tailored: ${coveragePercent(pair.tailored) ?? 0}%`}
          tone="info"
        />
      </div>
    </div>
  );
}

export function GapsPanel({ gaps }: { gaps: readonly string[] }) {
  if (!gaps.length) return null;
  return (
    <section
      aria-labelledby="keyword-gaps-title"
      className="grid gap-3 rounded-lg border border-warning/35 bg-warning-soft p-4"
    >
      <h3 id="keyword-gaps-title" className="flex items-center gap-2 text-sm font-semibold text-warning">
        <Icon name="info" /> Not in your verified profile
      </h3>
      <p className="text-sm">{GAPS_NOTICE}</p>
      <ul className="flex flex-wrap gap-1.5" aria-label="Skills not in your verified profile">
        {gaps.map((gap) => (
          <li
            key={gap}
            className="rounded-full border border-dashed border-warning/50 bg-background px-2 py-0.5 text-xs"
          >
            {gap}
          </li>
        ))}
      </ul>
      <Link
        href="/profile/review"
        className="inline-flex w-fit items-center gap-1 text-sm font-medium text-primary hover:underline"
      >
        Review your profile <Icon name="chevronRight" className="h-3.5 w-3.5" />
      </Link>
    </section>
  );
}

export function KeywordCoveragePanel({ coverage }: { coverage: KeywordCoverage }) {
  const keywords = sortKeywords(coverage.keywords);
  const gaps = gapList(coverage);
  const stuffing = stuffingStatus(coverage.stuffing);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Keyword coverage</CardTitle>
        <CardDescription>
          Job keywords found in the original and tailored resumes. Only keywords backed by your verified
          profile can appear.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <CoverageBars label="Required keywords" pair={coverage.required_coverage} />
          <CoverageBars label="Preferred keywords" pair={coverage.preferred_coverage} />
        </div>
        <Badge tone={stuffing.tone} className="w-fit whitespace-normal">
          <Icon name={coverage.stuffing.passed ? "check" : "alert"} className="h-3 w-3" />
          {stuffing.label}
        </Badge>
        {keywords.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-left text-sm">
              <caption className="sr-only">Keyword coverage by keyword</caption>
              <thead className="text-xs text-muted-foreground">
                <tr className="border-b border-border">
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Keyword
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Importance
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    In profile
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Original
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    Tailored
                  </th>
                </tr>
              </thead>
              <tbody>
                {keywords.map((k) => (
                  <tr key={`${k.importance}-${k.keyword}`} className="border-b border-border last:border-0">
                    <th scope="row" className="py-2 pr-3 font-medium">
                      {k.keyword}
                    </th>
                    <td className="py-2 pr-3">
                      <Badge tone={k.importance === "required" ? "primary" : "neutral"}>
                        {IMPORTANCE_LABELS[k.importance] ?? k.importance}
                      </Badge>
                    </td>
                    <td className="py-2 pr-3">
                      <Presence present={k.in_profile} />
                    </td>
                    <td className="py-2 pr-3">
                      <Presence present={k.in_original} />
                    </td>
                    <td className="py-2">
                      <Presence present={k.in_tailored} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">The job listed no keywords to check.</p>
        )}
        <GapsPanel gaps={gaps} />
      </CardContent>
    </Card>
  );
}
