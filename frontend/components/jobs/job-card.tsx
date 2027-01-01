"use client";

import Link from "next/link";
import { useState } from "react";

import { useJobAction } from "@/hooks/jobs";
import { safeExternalUrl } from "@/lib/urls";
import type { Job } from "@/lib/types";

import { PrepareApplicationButton } from "../applications/prepare-button";
import { ExternalLink } from "../common/external-link";
import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { Icon } from "../ui/icons";
import { MatchSummary } from "../match/score";
import { JobBadges, JobFacts, SkillChips } from "./job-meta";
import { RejectDialog } from "./reject-dialog";

export function JobCard({ job }: { job: Job }) {
  const action = useJobAction();
  const [rejecting, setRejecting] = useState(false);
  const original = safeExternalUrl(job.apply_url) ?? safeExternalUrl(job.source_url);
  const pendingType = action.isPending ? action.variables?.action.type : null;

  return (
    <article
      aria-labelledby={`job-${job.id}-title`}
      className="grid gap-3 rounded-xl border border-border bg-card p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid min-w-0 gap-1">
          <h3 id={`job-${job.id}-title`} className="text-base font-semibold tracking-tight">
            <Link
              href={`/jobs/${encodeURIComponent(job.id)}`}
              className="hover:underline focus-visible:outline-2 focus-visible:outline-ring"
            >
              {job.title}
            </Link>
          </h3>
          <p className="text-sm font-medium text-foreground/90">{job.company_name}</p>
        </div>
        <JobBadges job={job} />
      </div>
      <JobFacts job={job} />
      <SkillChips skills={job.skills} />
      {job.excluded_company ? (
        <Alert tone="warning">
          This company is on your excluded list. CareerPilot will not prepare applications for it.
        </Alert>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
        <p className="text-xs text-muted-foreground">
          Source: {job.source.name}
          {job.sources_count > 1 ? ` and ${job.sources_count - 1} more` : ""}
        </p>
        <MatchSummary match={job.match} />
      </div>
      <MutationError error={action.error} title="That did not work" />
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
        <Link href={`/jobs/${encodeURIComponent(job.id)}`} className={buttonClasses("outline", "sm")}>
          View details
        </Link>
        {job.excluded_company || job.user_state === "rejected" ? null : (
          <PrepareApplicationButton jobId={job.id} company={job.company_name} size="sm" />
        )}
        {job.user_state === "saved" ? (
          <Button
            size="sm"
            variant="ghost"
            loading={pendingType === "unsave"}
            onClick={() => action.mutate({ id: job.id, action: { type: "unsave" } })}
          >
            <Icon name="star" /> Unsave
          </Button>
        ) : job.user_state !== "rejected" ? (
          <Button
            size="sm"
            variant="ghost"
            loading={pendingType === "save"}
            onClick={() => action.mutate({ id: job.id, action: { type: "save" } })}
          >
            <Icon name="star" /> Save
          </Button>
        ) : null}
        {job.user_state === "rejected" ? (
          <Button
            size="sm"
            variant="ghost"
            loading={pendingType === "restore"}
            onClick={() => action.mutate({ id: job.id, action: { type: "restore" } })}
          >
            Restore
          </Button>
        ) : (
          <Button size="sm" variant="ghost" onClick={() => setRejecting(true)}>
            <Icon name="ban" /> Reject
          </Button>
        )}
        {original ? (
          <ExternalLink href={original} className="ml-auto text-sm">
            Open original posting
          </ExternalLink>
        ) : null}
      </div>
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
    </article>
  );
}
