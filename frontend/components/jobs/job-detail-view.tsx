"use client";

import Link from "next/link";
import { useState } from "react";

import { useJob, useJobAction, useResolveDuplicate } from "@/hooks/jobs";
import { isApiError } from "@/lib/api/errors";
import { formatDateTime, humanize, relativeDay } from "@/lib/format";
import { safeExternalUrl } from "@/lib/urls";
import type { JobDetail, ProbableDuplicate } from "@/lib/types";

import { PrepareApplicationButton } from "../applications/prepare-button";
import { ExternalLink } from "../common/external-link";
import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Skeleton } from "../ui/skeleton";
import { MatchReportPanel } from "../match/match-report-panel";
import { MatchSummary } from "../match/score";
import { JobBadges, JobFacts, SkillChips } from "./job-meta";
import { JobTailorPanel } from "./job-tailor-panel";
import { RejectDialog } from "./reject-dialog";

function scoreLabel(score: number): string {
  return score >= 0 && score <= 1 ? `${Math.round(score * 100)}% similar` : `Similarity ${score.toFixed(2)}`;
}

function Timeline({ job }: { job: JobDetail }) {
  const rows: Array<{ label: string; iso: string | null; empty: string }> = [
    { label: "Posted by the employer", iso: job.posted_at, empty: "Posting date not published" },
    { label: "First found by CareerPilot", iso: job.first_discovered_at, empty: "—" },
    { label: "Last checked that it is still open", iso: job.last_verified_at, empty: "Not verified yet" },
  ];
  return (
    <ol className="grid gap-3">
      {rows.map((row) => (
        <li key={row.label} className="grid grid-cols-[auto_minmax(0,1fr)] gap-3">
          <span
            aria-hidden="true"
            className={
              row.iso ? "mt-1.5 h-2 w-2 rounded-full bg-primary" : "mt-1.5 h-2 w-2 rounded-full bg-border"
            }
          />
          <div className="grid">
            <span className="text-sm font-medium">{row.label}</span>
            {row.iso ? (
              <time dateTime={row.iso} className="text-sm text-muted-foreground">
                {formatDateTime(row.iso)} ({relativeDay(row.iso)})
              </time>
            ) : (
              <span className="text-sm text-muted-foreground">{row.empty}</span>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

function DuplicateRow({ jobId, duplicate }: { jobId: string; duplicate: ProbableDuplicate }) {
  const resolve = useResolveDuplicate();
  const pending = resolve.isPending ? resolve.variables?.decision : null;
  return (
    <li className="grid gap-2 rounded-lg border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link href={`/jobs/${encodeURIComponent(duplicate.id)}`} className="font-medium hover:underline">
          {duplicate.title} · {duplicate.company_name}
        </Link>
        <Badge tone="info">{scoreLabel(duplicate.score)}</Badge>
      </div>
      {duplicate.reasons.length ? (
        <ul className="flex flex-wrap gap-1.5 text-xs text-muted-foreground">
          {duplicate.reasons.map((reason) => (
            <li key={reason} className="rounded bg-muted px-1.5 py-0.5">
              {humanize(reason)}
            </li>
          ))}
        </ul>
      ) : null}
      <MutationError error={resolve.error} />
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="outline"
          loading={pending === "duplicate"}
          disabled={resolve.isPending}
          onClick={() => resolve.mutate({ id: jobId, otherId: duplicate.id, decision: "duplicate" })}
        >
          Same job, merge
        </Button>
        <Button
          size="sm"
          variant="ghost"
          loading={pending === "not_duplicate"}
          disabled={resolve.isPending}
          onClick={() => resolve.mutate({ id: jobId, otherId: duplicate.id, decision: "not_duplicate" })}
        >
          Different jobs
        </Button>
      </div>
    </li>
  );
}

function Detail({ job }: { job: JobDetail }) {
  const action = useJobAction();
  const [rejecting, setRejecting] = useState(false);
  const pendingType = action.isPending ? action.variables?.action.type : null;
  const original = safeExternalUrl(job.apply_url) ?? safeExternalUrl(job.source_url);

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="grid content-start gap-6">
        <div className="grid gap-3">
          <Link
            href="/jobs"
            className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
          >
            <Icon name="chevronLeft" /> All jobs
          </Link>
          <div className="grid gap-1">
            <h1 className="text-2xl font-semibold tracking-tight">{job.title}</h1>
            <p className="text-base font-medium text-foreground/90">{job.company_name}</p>
          </div>
          <JobBadges job={job} />
          <JobFacts job={job} />
          <SkillChips skills={job.skills} limit={20} />
          <MatchSummary match={job.match} />
        </div>
        {job.excluded_company ? (
          <Alert tone="warning" title="Excluded company">
            This company is on your excluded list. CareerPilot will not prepare applications for it.
          </Alert>
        ) : null}
        {job.user_state === "rejected" ? (
          <Alert tone="neutral" title="You rejected this job">
            {job.rejection_reason ? `Reason: ${job.rejection_reason}` : "No reason given."}
          </Alert>
        ) : null}
        <MutationError error={action.error} title="That did not work" />
        <div className="flex flex-wrap gap-2">
          {job.excluded_company || job.user_state === "rejected" ? null : (
            <PrepareApplicationButton jobId={job.id} company={job.company_name} />
          )}
          {job.user_state === "saved" ? (
            <Button
              variant="outline"
              loading={pendingType === "unsave"}
              onClick={() => action.mutate({ id: job.id, action: { type: "unsave" } })}
            >
              <Icon name="star" /> Unsave
            </Button>
          ) : job.user_state !== "rejected" ? (
            <Button
              loading={pendingType === "save"}
              onClick={() => action.mutate({ id: job.id, action: { type: "save" } })}
            >
              <Icon name="star" /> Save
            </Button>
          ) : null}
          {job.user_state === "rejected" ? (
            <Button
              variant="outline"
              loading={pendingType === "restore"}
              onClick={() => action.mutate({ id: job.id, action: { type: "restore" } })}
            >
              Restore
            </Button>
          ) : (
            <Button variant="outline" onClick={() => setRejecting(true)}>
              <Icon name="ban" /> Reject
            </Button>
          )}
          <Button
            variant="outline"
            loading={pendingType === "verify"}
            onClick={() => action.mutate({ id: job.id, action: { type: "verify" } })}
          >
            <Icon name="refresh" /> Verify now
          </Button>
          <a href="#tailor" className={buttonClasses("outline")}>
            <Icon name="resume" /> Tailor resume
          </a>
          {original ? (
            <a href={original} target="_blank" rel="noopener noreferrer" className={buttonClasses("ghost")}>
              Open original posting <Icon name="external" />
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          ) : null}
        </div>
        {action.isSuccess && action.variables?.action.type === "verify" ? (
          <Alert tone="success" live="polite">
            Checked just now. Status: {humanize(job.status)}.
          </Alert>
        ) : null}
        <MatchReportPanel jobId={job.id} />
        <JobTailorPanel jobId={job.id} />
        <Card>
          <CardHeader>
            <CardTitle>Job description</CardTitle>
          </CardHeader>
          <CardContent>
            {job.description_text ? (
              // Plain text only: rendered as a React text node with preserved line breaks, never as HTML.
              <div className="max-w-prose text-sm leading-relaxed whitespace-pre-wrap break-words">
                {job.description_text}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">The source did not include a description.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <aside className="grid content-start gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Timeline</CardTitle>
          </CardHeader>
          <CardContent>
            <Timeline job={job} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Where this job came from</CardTitle>
          </CardHeader>
          <CardContent>
            {job.source_references.length === 0 ? (
              <p className="text-sm text-muted-foreground">{job.source.name}</p>
            ) : (
              <ul className="grid gap-3">
                {job.source_references.map((ref) => (
                  <li key={`${ref.source_key}-${ref.external_id}`} className="grid gap-0.5 text-sm">
                    <span className="flex items-center gap-2 font-medium">
                      {ref.source_name}
                      {job.source.is_mock && ref.source_key === job.source.key ? (
                        <Badge tone="warning">Demo data</Badge>
                      ) : null}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      ID {ref.external_id} · fetched {formatDateTime(ref.fetched_at)}
                    </span>
                    {ref.source_url ? (
                      <ExternalLink href={ref.source_url} className="text-xs">
                        View at source
                      </ExternalLink>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Possible duplicates</CardTitle>
          </CardHeader>
          <CardContent>
            {job.probable_duplicates.length === 0 ? (
              <p className="text-sm text-muted-foreground">None found.</p>
            ) : (
              <ul className="grid gap-2">
                {job.probable_duplicates.map((d) => (
                  <DuplicateRow key={d.id} jobId={job.id} duplicate={d} />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </aside>

      {rejecting ? (
        <RejectDialog
          open
          jobTitle={job.title}
          onClose={() => {
            action.reset();
            setRejecting(false);
          }}
          pending={pendingType === "reject"}
          error={action.error}
          onConfirm={(reason) =>
            action.mutate(
              { id: job.id, action: { type: "reject", reason } },
              { onSuccess: () => setRejecting(false) },
            )
          }
        />
      ) : null}
    </div>
  );
}

export function JobDetailView({ id }: { id: string }) {
  const job = useJob(id);
  if (job.isPending) {
    return (
      <div className="mx-auto grid max-w-6xl gap-4" role="status" aria-label="Loading job">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-6 w-1/3" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (job.isError) {
    if (isApiError(job.error) && job.error.status === 404) {
      return (
        <div className="mx-auto max-w-xl">
          <EmptyState
            title="Job not found"
            description="It may have been merged into another job or removed."
            action={
              <Link href="/jobs" className={buttonClasses("outline")}>
                Back to jobs
              </Link>
            }
          />
        </div>
      );
    }
    return (
      <div className="mx-auto max-w-3xl">
        <ErrorState error={job.error} title="Could not load this job" onRetry={() => job.refetch()} />
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-6xl">
      <Detail job={job.data} />
    </div>
  );
}
