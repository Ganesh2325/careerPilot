"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { costSummary } from "@/lib/agent-format";
import { saveDownload } from "@/lib/browser";
import { formatDateTime, freshnessBadge, humanize, relativeDay, WORK_MODE_LABELS } from "@/lib/format";
import { pageCountLabel } from "@/lib/generation";
import { confidenceLabel, formatScore, narrativeSourceLabel } from "@/lib/match";
import { reportFileName, reportToText } from "@/lib/report-text";
import { safeExternalUrl } from "@/lib/urls";
import type { ReportDocument, ReportTopMatch, WorkflowDetail, WorkflowReport } from "@/lib/types";

import { ExternalLink } from "../common/external-link";
import { CategoryBadge, ScoreBar, ScoreRing } from "../match/score";
import { DecisionBadge, QualityBadge } from "../resumes/generation-badges";
import { GAPS_NOTICE } from "../resumes/keyword-coverage-panel";
import { ExplanationBlock, ReasonLists, SkillList } from "../match/match-report-panel";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Icon } from "../ui/icons";

function Section({
  title,
  description,
  children,
  id,
}: {
  title: string;
  description?: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  return (
    <Card id={id} className="scroll-mt-20">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description ? <CardDescription>{description}</CardDescription> : null}
      </CardHeader>
      <CardContent className="grid gap-4">{children}</CardContent>
    </Card>
  );
}

/** Plain text with blank-line paragraphs; never HTML. */
function Paragraphs({ text }: { text: string }) {
  const paragraphs = text
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
  return (
    <div className="grid max-w-prose gap-3 text-sm leading-relaxed">
      {paragraphs.map((p, i) => (
        <p key={i} className="whitespace-pre-wrap">
          {p}
        </p>
      ))}
    </div>
  );
}

function InternalOrExternal({ href, children }: { href: string; children: ReactNode }) {
  if (href.startsWith("/") && !href.startsWith("//") && !href.startsWith("/\\")) {
    return (
      <Link href={href} className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
        {children} <Icon name="chevronRight" className="h-3.5 w-3.5" />
      </Link>
    );
  }
  return <ExternalLink href={href}>{children}</ExternalLink>;
}

function TopMatchCard({ match, rank }: { match: ReportTopMatch; rank: number }) {
  const fresh = freshnessBadge({
    freshness: { status: match.freshness_status, age_days: null, is_stale: false },
    status: "active",
  });
  const posted = relativeDay(match.posted_at);
  const apply = safeExternalUrl(match.apply_url);
  return (
    <article
      aria-labelledby={`match-${match.job_id}`}
      className="grid gap-4 rounded-xl border border-border bg-card p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-start gap-4">
        <ScoreRing score={match.score} />
        <div className="grid min-w-0 flex-1 gap-1">
          <p className="text-xs text-muted-foreground">#{rank}</p>
          <h4 id={`match-${match.job_id}`} className="text-base font-semibold tracking-tight">
            <Link href={`/jobs/${encodeURIComponent(match.job_id)}`} className="hover:underline">
              {match.title}
            </Link>
          </h4>
          <p className="text-sm text-foreground/90">
            {match.company_name}
            {match.location_text ? ` · ${match.location_text}` : ""} ·{" "}
            {WORK_MODE_LABELS[match.work_mode] ?? match.work_mode}
          </p>
          <div className="flex flex-wrap items-center gap-1.5">
            <CategoryBadge category={match.category} />
            <Badge>{confidenceLabel(match.confidence)}</Badge>
            <Badge tone={fresh.tone}>{fresh.label}</Badge>
            <span className="text-xs text-muted-foreground">
              {posted ? `Posted ${posted}` : "Posting date unknown"}
            </span>
          </div>
        </div>
      </div>
      <div className="grid gap-3">
        <SkillList label="Matched skills" skills={match.matched_skills} variant="owned" />
        <SkillList label="Missing required skills" skills={match.missing_required_skills} variant="gap" />
      </div>
      <ReasonLists reasonsFor={match.reasons_for} reasonsAgainst={match.reasons_against} />
      <ExplanationBlock text={match.explanation} source={match.explanation_source} />
      <div className="flex flex-wrap items-center gap-3 border-t border-border pt-3 text-sm">
        <Link href={`/jobs/${encodeURIComponent(match.job_id)}`} className={buttonClasses("outline", "sm")}>
          Job details
        </Link>
        {apply ? <ExternalLink href={apply}>Original posting</ExternalLink> : null}
      </div>
    </article>
  );
}

function PreparedResume({ doc }: { doc: ReportDocument }) {
  return (
    <article
      aria-labelledby={`doc-${doc.generation_id}`}
      className="grid gap-3 rounded-xl border border-border bg-card p-4 shadow-xs"
    >
      <div className="grid gap-1">
        <h4 id={`doc-${doc.generation_id}`} className="text-base font-semibold tracking-tight">
          <Link href={`/jobs/${encodeURIComponent(doc.job_id)}`} className="hover:underline">
            {doc.title}
          </Link>
        </h4>
        <p className="text-sm text-foreground/90">{doc.company_name}</p>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <DecisionBadge decision={doc.decision} />
        <QualityBadge passed={doc.quality_passed} />
        <Badge>{pageCountLabel(doc.page_count)}</Badge>
        <Badge>
          {doc.changes_count} change{doc.changes_count === 1 ? "" : "s"}
        </Badge>
      </div>
      {doc.gaps.length ? (
        <div className="grid gap-1.5">
          <p className="text-xs text-muted-foreground">{GAPS_NOTICE}</p>
          <ul
            className="flex flex-wrap gap-1.5"
            aria-label={`Skills for ${doc.title} not in your verified profile`}
          >
            {doc.gaps.map((gap) => (
              <li
                key={gap}
                className="rounded-full border border-dashed border-warning/50 bg-warning-soft px-2 py-0.5 text-xs"
              >
                {gap}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="border-t border-border pt-3">
        <Link
          href={`/resumes/tailor/${encodeURIComponent(doc.generation_id)}`}
          className={buttonClasses("outline", "sm")}
        >
          Review resume
        </Link>
      </div>
    </article>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-border p-3">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function ReportActions({ workflow, report }: { workflow: WorkflowDetail; report: WorkflowReport }) {
  const [status, setStatus] = useState<string | null>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(reportToText(report, { workflow, origin: window.location.origin }));
      setStatus("Report copied as text.");
    } catch {
      setStatus("Copying is not available in this browser. Use Download JSON instead.");
    }
  }
  function download() {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const filename = reportFileName(workflow.id);
    saveDownload({ blob, filename }, filename);
    setStatus("Download started.");
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="outline" onClick={copy}>
        <Icon name="copy" /> Copy report as text
      </Button>
      <Button size="sm" variant="outline" onClick={download}>
        <Icon name="download" /> Download JSON
      </Button>
      <span role="status" className="text-xs text-muted-foreground">
        {status}
      </span>
    </div>
  );
}

export function ReportView({ workflow, report }: { workflow: WorkflowDetail; report: WorkflowReport }) {
  const i = report.interpretation;
  const s = report.stats;
  const maxGap = Math.max(1, ...report.skill_gaps.map((g) => g.jobs_requiring));
  const interpretation: Array<[string, string]> = [
    ["Roles", i.roles.join(", ")],
    ["Locations", i.locations.join(", ")],
    ["Work modes", i.work_modes.map(humanize).join(", ")],
    ["Experience", i.experience ?? ""],
    ["Posted within", i.freshness_days ? `${i.freshness_days} days` : ""],
    ["Target", i.target_count ? `${i.target_count} jobs` : ""],
    ["Skills", i.skills.join(", ")],
    ["Notes", i.notes ?? ""],
  ];
  const shownInterpretation = interpretation.filter(([, v]) => v);

  return (
    <div id="report" className="grid scroll-mt-20 gap-4">
      {!report.qa.passed ? (
        <Alert tone="warning" title="These results need review" live="polite">
          One or more quality checks did not pass. Check the flagged items below before relying on these
          matches.
        </Alert>
      ) : null}

      <Card>
        <CardHeader className="gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={report.narrative_source === "llm" ? "primary" : "neutral"}>
              {report.narrative_source === "llm" ? <Icon name="sparkle" className="h-3 w-3" /> : null}
              {narrativeSourceLabel(report.narrative_source)}
            </Badge>
            <span className="text-xs text-muted-foreground">
              Generated {formatDateTime(report.generated_at)}
            </span>
          </div>
          <h2 className="text-xl font-semibold tracking-tight">{report.headline}</h2>
          <ReportActions workflow={workflow} report={report} />
        </CardHeader>
        <CardContent className="grid gap-5">
          {report.overview.trim() ? <Paragraphs text={report.overview} /> : null}
          {shownInterpretation.length ? (
            <div className="grid gap-2">
              <h3 className="text-sm font-semibold">How your request was understood</h3>
              <dl className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
                {shownInterpretation.map(([label, value]) => (
                  <div key={label} className="flex gap-2">
                    <dt className="shrink-0 text-muted-foreground">{label}:</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ) : null}
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Sources searched" value={s.sources_searched} />
            <Stat label="Sources failed" value={s.sources_failed} />
            <Stat label="Jobs fetched" value={s.jobs_fetched} />
            <Stat label="New jobs" value={s.new_jobs} />
            <Stat label="Duplicates removed" value={s.duplicates_removed} />
            <Stat label="Filtered out" value={s.filtered_out} />
            <Stat label="Evaluated" value={s.evaluated} />
            <Stat label="Shortlisted" value={s.shortlisted} />
          </dl>
        </CardContent>
      </Card>

      <Section
        title="Quality checks"
        description={
          report.qa.passed ? "Every check passed." : "Some checks failed. Treat these results with care."
        }
      >
        <ul className="grid gap-2">
          {report.qa.checks.map((check) => (
            <li key={check.name} className="flex gap-2 text-sm">
              <Icon
                name={check.passed ? "check" : "alert"}
                className={check.passed ? "mt-0.5 text-success" : "mt-0.5 text-danger"}
              />
              <span>
                <span className="font-medium">{check.name}</span>
                <span className="sr-only">{check.passed ? " passed" : " failed"}</span>
                {check.detail ? <span className="text-muted-foreground"> — {check.detail}</span> : null}
              </span>
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Top matches"
        description={`${report.top_matches.length} job${report.top_matches.length === 1 ? "" : "s"} ranked by match score.`}
      >
        {report.top_matches.length === 0 ? (
          <p className="text-sm text-muted-foreground">No job met the shortlist criteria in this run.</p>
        ) : (
          <ol className="grid gap-3">
            {report.top_matches.map((m, index) => (
              <li key={m.job_id}>
                <TopMatchCard match={m} rank={index + 1} />
              </li>
            ))}
          </ol>
        )}
      </Section>

      {report.documents?.length ? (
        <Section
          title="Prepared resumes"
          description="Prepared from your verified profile for the top matches. Review each one before using it."
        >
          <ul className="grid gap-3 md:grid-cols-2">
            {report.documents.map((doc) => (
              <li key={doc.generation_id}>
                <PreparedResume doc={doc} />
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {report.other_evaluated.length ? (
        <Section title="Other evaluated jobs">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[32rem] text-left text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr className="border-b border-border">
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Job
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Score
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Category
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    Main reason
                  </th>
                </tr>
              </thead>
              <tbody>
                {report.other_evaluated.map((o) => (
                  <tr key={o.job_id} className="border-b border-border last:border-0">
                    <td className="py-2 pr-3">
                      <Link
                        href={`/jobs/${encodeURIComponent(o.job_id)}`}
                        className="font-medium hover:underline"
                      >
                        {o.title}
                      </Link>
                      <span className="block text-xs text-muted-foreground">{o.company_name}</span>
                    </td>
                    <td className="py-2 pr-3 tabular-nums">{formatScore(o.score)}</td>
                    <td className="py-2 pr-3">
                      <CategoryBadge category={o.category} short />
                    </td>
                    <td className="py-2 text-muted-foreground">{o.primary_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      ) : null}

      {report.filtered_out.length ? (
        <Card>
          <details className="group">
            <summary className="flex cursor-pointer items-center justify-between gap-3 p-5 text-base font-semibold tracking-tight">
              <span>Filtered out ({report.filtered_out.length})</span>
              <Icon name="chevronDown" className="text-muted-foreground group-open:rotate-180" />
            </summary>
            <ul className="grid gap-2 px-5 pb-5">
              {report.filtered_out.map((f) => (
                <li key={f.job_id} className="grid gap-0.5 rounded-lg border border-border p-3 text-sm">
                  <Link
                    href={`/jobs/${encodeURIComponent(f.job_id)}`}
                    className="font-medium hover:underline"
                  >
                    {f.title} · {f.company_name}
                  </Link>
                  <span className="text-muted-foreground">{f.reason}</span>
                </li>
              ))}
            </ul>
          </details>
        </Card>
      ) : null}

      {report.skill_gaps.length ? (
        <Section
          title="Skill gaps"
          description="Skills the evaluated jobs ask for that your verified profile does not show."
        >
          <ul className="grid gap-2.5">
            {report.skill_gaps.map((gap) => (
              <li
                key={gap.skill}
                className="grid gap-1 sm:grid-cols-[10rem_minmax(0,1fr)_4rem] sm:items-center sm:gap-3"
              >
                <span className="text-sm font-medium">{gap.skill}</span>
                <ScoreBar
                  percent={(gap.jobs_requiring / maxGap) * 100}
                  label={`${gap.skill}: required by ${gap.jobs_requiring} jobs`}
                  tone="warning"
                />
                <span className="text-xs text-muted-foreground tabular-nums">
                  {gap.jobs_requiring} job{gap.jobs_requiring === 1 ? "" : "s"}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {report.sources.length ? (
        <Section title="Sources">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[32rem] text-left text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr className="border-b border-border">
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Source
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Status
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Fetched
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    New
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    Error
                  </th>
                </tr>
              </thead>
              <tbody>
                {report.sources.map((src) => (
                  <tr key={src.key} className="border-b border-border last:border-0">
                    <td className="py-2 pr-3 font-medium">{src.name}</td>
                    <td className="py-2 pr-3">
                      <Badge
                        tone={
                          src.status === "completed"
                            ? "success"
                            : src.status === "failed"
                              ? "danger"
                              : "neutral"
                        }
                      >
                        {humanize(src.status)}
                      </Badge>
                    </td>
                    <td className="py-2 pr-3 tabular-nums">{src.fetched}</td>
                    <td className="py-2 pr-3 tabular-nums">{src.new}</td>
                    <td className="py-2 text-muted-foreground">
                      {src.error_message ?? src.error_code ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      ) : null}

      {report.recommendations.length || report.limitations.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {report.recommendations.length ? (
            <Section title="Recommendations">
              <ul className="grid list-disc gap-1.5 pl-5 text-sm">
                {report.recommendations.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </Section>
          ) : null}
          {report.limitations.length ? (
            <Section title="Limitations">
              <ul className="grid list-disc gap-1.5 pl-5 text-sm text-muted-foreground">
                {report.limitations.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
            </Section>
          ) : null}
        </div>
      ) : null}

      {report.skipped_outcomes.length ? (
        <Section
          title="Not done in this phase"
          description="You asked for these; they arrive in a later phase."
        >
          <ul className="grid gap-2">
            {report.skipped_outcomes.map((o) => (
              <li key={o.outcome} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span>{o.outcome}</span>
                <Badge tone="primary">Available in Phase {o.available_in_phase}</Badge>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {report.next_steps.length ? (
        <Section title="Next steps">
          <ul className="grid gap-2 text-sm">
            {report.next_steps.map((n) => (
              <li key={`${n.title}-${n.href}`}>
                <InternalOrExternal href={n.href}>{n.title}</InternalOrExternal>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <p className="text-xs text-muted-foreground">AI usage for this report: {costSummary(report.cost)}</p>
    </div>
  );
}
