"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { useJobMatch } from "@/hooks/jobs";
import { isApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  componentScale,
  confidenceLabel,
  EXPERIENCE_FIT_LABELS,
  explanationSourceLabel,
  fitLabel,
  formatScore,
  toPercent,
} from "@/lib/match";
import type { MatchReport } from "@/lib/types";

import { ErrorState } from "../common/query-state";
import { Badge } from "../ui/badge";
import { buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Skeleton } from "../ui/skeleton";
import { CategoryBadge, ScoreBar, ScoreRing } from "./score";

/** Skills the candidate has (verified) versus skills the job asks for that are missing. */
export function SkillList({
  label,
  skills,
  variant,
}: {
  label: string;
  skills: readonly string[];
  variant: "owned" | "gap" | "optional-gap";
}) {
  if (!skills.length) return null;
  return (
    <div className="grid gap-1.5">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <ul className="flex flex-wrap gap-1.5" aria-label={label}>
        {skills.map((skill) => (
          <li
            key={skill}
            className={
              variant === "owned"
                ? "inline-flex items-center gap-1 rounded-md bg-success-soft px-2 py-0.5 text-xs text-success"
                : variant === "gap"
                  ? "inline-flex items-center gap-1 rounded-md border border-dashed border-danger/50 px-2 py-0.5 text-xs text-danger"
                  : "inline-flex items-center gap-1 rounded-md border border-dashed border-border px-2 py-0.5 text-xs text-muted-foreground"
            }
          >
            <Icon name={variant === "owned" ? "check" : "minus"} className="h-3 w-3" />
            {skill}
            <span className="sr-only">{variant === "owned" ? " (you have this)" : " (missing)"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ReasonLists({
  reasonsFor,
  reasonsAgainst,
}: {
  reasonsFor: string[];
  reasonsAgainst: string[];
}) {
  if (!reasonsFor.length && !reasonsAgainst.length) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {reasonsFor.length ? (
        <div className="grid content-start gap-1.5">
          <p className="text-xs font-medium text-success">Why it fits</p>
          <ul className="grid gap-1 text-sm">
            {reasonsFor.map((r) => (
              <li key={r} className="flex gap-2">
                <Icon name="check" className="mt-0.5 text-success" />
                <span>{r}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {reasonsAgainst.length ? (
        <div className="grid content-start gap-1.5">
          <p className="text-xs font-medium text-warning">Concerns</p>
          <ul className="grid gap-1 text-sm">
            {reasonsAgainst.map((r) => (
              <li key={r} className="flex gap-2">
                <Icon name="alert" className="mt-0.5 text-warning" />
                <span>{r}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function ExplanationBlock({ text, source }: { text: string; source: string }) {
  if (!text.trim()) return null;
  return (
    <div className="grid gap-1.5 rounded-lg bg-muted p-3">
      <Badge tone={source === "llm" ? "primary" : "neutral"} className="w-fit">
        {source === "llm" ? <Icon name="sparkle" className="h-3 w-3" /> : null}
        {explanationSourceLabel(source)}
      </Badge>
      <p className="text-sm leading-relaxed whitespace-pre-wrap">{text}</p>
    </div>
  );
}

function FitRow({ label, children, detail }: { label: string; children: ReactNode; detail: string }) {
  return (
    <div className="grid gap-0.5">
      <dt className="flex flex-wrap items-center gap-2 text-sm font-medium">
        {label} {children}
      </dt>
      <dd className="text-sm text-muted-foreground">{detail || "No details."}</dd>
    </div>
  );
}

function Report({ match }: { match: MatchReport }) {
  const weightScale = componentScale(match.components.map((c) => c.weight));
  const scoreScale = componentScale(match.components.map((c) => c.score));
  const location = fitLabel(match.location.fit);
  const salary = fitLabel(match.salary.fit);
  const exp = match.experience;
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center gap-4">
        <ScoreRing score={match.score} size={64} />
        <div className="grid gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <CategoryBadge category={match.category} />
            <Badge>{confidenceLabel(match.confidence)}</Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            Evaluated {formatDateTime(match.computed_at)} against profile version {match.profile_version}
          </p>
        </div>
      </div>

      {match.components.length ? (
        <section className="grid gap-3" aria-label="Score components">
          <h3 className="text-sm font-semibold">How the score was built</h3>
          <ul className="grid gap-3">
            {match.components.map((c) => (
              <li key={c.key} className="grid gap-1.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
                  <span className="font-medium">{c.label}</span>
                  <span className="text-xs text-muted-foreground tabular-nums">
                    {toPercent(c.score, scoreScale)}/100 · weight {toPercent(c.weight, weightScale)}%
                  </span>
                </div>
                <ScoreBar percent={toPercent(c.score, scoreScale)} label={`${c.label} score`} />
                {c.evidence.length ? (
                  <ul className="grid gap-0.5 pl-1 text-xs text-muted-foreground">
                    {c.evidence.map((e) => (
                      <li key={e}>· {e}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <div className="grid gap-3">
        <SkillList label="Skills you have" skills={match.matched_skills} variant="owned" />
        <SkillList label="Missing required skills" skills={match.missing_required_skills} variant="gap" />
        <SkillList
          label="Missing preferred skills"
          skills={match.missing_preferred_skills}
          variant="optional-gap"
        />
      </div>

      <dl className="grid gap-3 sm:grid-cols-3">
        <FitRow label="Experience" detail={exp.detail}>
          <Badge tone={exp.fit === "meets" ? "success" : exp.fit === "below" ? "danger" : "neutral"}>
            {EXPERIENCE_FIT_LABELS[exp.fit] ?? exp.fit}
          </Badge>
        </FitRow>
        <FitRow label="Location" detail={match.location.detail}>
          <Badge tone={location.tone}>{location.label}</Badge>
        </FitRow>
        <FitRow label="Salary" detail={match.salary.detail}>
          <Badge tone={salary.tone}>{salary.label}</Badge>
        </FitRow>
      </dl>

      {match.eligibility_concerns.length ? (
        <div className="grid gap-1.5 rounded-lg border border-warning/35 bg-warning-soft p-3">
          <p className="text-sm font-semibold text-warning">Eligibility concerns</p>
          <ul className="grid gap-1 text-sm">
            {match.eligibility_concerns.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <ReasonLists reasonsFor={match.reasons_for} reasonsAgainst={match.reasons_against} />
      <ExplanationBlock text={match.explanation} source={match.explanation_source} />
      {match.disclaimer ? <p className="text-xs text-muted-foreground">{match.disclaimer}</p> : null}
    </div>
  );
}

/** Match report on the job detail page, from GET /jobs/{id}/match/. */
export function MatchReportPanel({ jobId }: { jobId: string }) {
  const match = useJobMatch(jobId);
  const notEvaluated = match.isError && isApiError(match.error) && match.error.status === 404;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Match report</CardTitle>
        <CardDescription>
          {match.isSuccess
            ? `Score ${formatScore(match.data.score)}`
            : "How this job fits your verified profile."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {match.isPending ? (
          <div role="status" aria-label="Loading match report" className="grid gap-2">
            <Skeleton className="h-16 w-1/2" />
            <Skeleton className="h-24" />
          </div>
        ) : notEvaluated ? (
          <EmptyState
            icon={<Icon name="assistant" />}
            title="Not evaluated yet — ask the assistant to evaluate this job"
            description="Match scores come from an assistant workflow that compares the job with your verified profile."
            action={
              <Link href="/assistant" className={buttonClasses("outline", "sm")}>
                Open the assistant
              </Link>
            }
          />
        ) : match.isError ? (
          <ErrorState
            error={match.error}
            title="Could not load the match report"
            onRetry={() => match.refetch()}
            retrying={match.isFetching}
          />
        ) : (
          <Report match={match.data} />
        )}
      </CardContent>
    </Card>
  );
}
