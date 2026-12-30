"use client";

import Link from "next/link";

import { useCancelWorkflow, useWorkflowLive } from "@/hooks/agent";
import { costSummary, laterPhase } from "@/lib/agent-format";
import { progressPercent, isWorkflowTerminal } from "@/lib/workflow-state";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { Icon } from "../ui/icons";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";
import { LiveIndicator, ProviderBadge, WorkflowStatusBadge } from "./badges";
import { IntentSummary } from "./intent-summary";
import { StageStepper } from "./stage-stepper";

/** Inline card in the chat thread: stages, progress, interpreted intent and provider, live. */
export function LiveWorkflowCard({ workflowId }: { workflowId: string }) {
  const workflow = useWorkflowLive(workflowId);
  const cancel = useCancelWorkflow();

  if (workflow.isPending) {
    return (
      <div
        role="status"
        aria-label="Loading workflow"
        className="grid gap-2 rounded-xl border border-border p-4"
      >
        <Skeleton className="h-5 w-1/2" />
        <Skeleton className="h-2 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (workflow.isError) {
    return (
      <ErrorState
        error={workflow.error}
        title="Could not load this workflow"
        onRetry={() => workflow.refetch()}
        retrying={workflow.isFetching}
      />
    );
  }
  const data = workflow.data;
  const terminal = isWorkflowTerminal(data.status);
  const percent = progressPercent(data.progress);
  const href = `/agents/workflows/${encodeURIComponent(data.id)}`;

  return (
    <section
      aria-labelledby={`wf-${data.id}-title`}
      className="grid gap-4 rounded-xl border border-border bg-card p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="grid min-w-0 gap-1">
          <h3 id={`wf-${data.id}-title`} className="text-sm font-semibold tracking-tight">
            {data.title || "Job search workflow"}
          </h3>
          <div className="flex flex-wrap items-center gap-1.5">
            <WorkflowStatusBadge status={data.status} />
            <ProviderBadge provider={data.provider} />
            <LiveIndicator state={workflow.liveState} />
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {!terminal ? (
            <Button
              size="sm"
              variant="outline"
              loading={cancel.isPending}
              onClick={() => cancel.mutate(data.id)}
            >
              <Icon name="stop" /> Cancel
            </Button>
          ) : null}
          <Link href={href} className={buttonClasses("ghost", "sm")}>
            Full workflow <Icon name="chevronRight" />
          </Link>
        </div>
      </div>

      <div className="grid gap-1.5">
        <div className="flex justify-between text-xs text-muted-foreground">
          <span>Progress</span>
          <span className="tabular-nums">
            {data.progress.total ? `${data.progress.completed} of ${data.progress.total}` : "Planning…"}
          </span>
        </div>
        <Progress value={terminal ? 100 : percent} label="Workflow progress" />
      </div>

      <MutationError error={cancel.error} title="Could not cancel" />
      {data.error ? (
        <Alert tone="danger" title="The workflow stopped with an error">
          {data.error.message}
        </Alert>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        <IntentSummary intent={data.intent} source={data.intent_source} />
        <StageStepper stages={data.stages} laterPhase={laterPhase(data.report?.skipped_outcomes)} />
      </div>

      {data.report ? (
        <div className="grid gap-2 rounded-lg bg-muted p-3">
          <p className="text-sm font-semibold">{data.report.headline}</p>
          <p className="text-xs text-muted-foreground">
            {data.report.stats.evaluated} evaluated · {data.report.stats.shortlisted} shortlisted ·{" "}
            {data.report.top_matches.length} top matches
          </p>
          {!data.report.qa.passed ? (
            <p className="flex items-center gap-1.5 text-xs font-medium text-warning">
              <Icon name="alert" className="h-3.5 w-3.5" /> Quality checks flagged issues. Review before
              acting.
            </p>
          ) : null}
          <div>
            <Link href={`${href}#report`} className={buttonClasses("primary", "sm")}>
              View report
            </Link>
          </div>
        </div>
      ) : null}
      {terminal ? <p className="text-xs text-muted-foreground">AI usage: {costSummary(data.cost)}</p> : null}
    </section>
  );
}
