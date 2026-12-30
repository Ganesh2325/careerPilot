"use client";

import Link from "next/link";

import { useCancelWorkflow, useWorkflowLive } from "@/hooks/agent";
import { costSummary, elapsedMs, formatDuration, laterPhase } from "@/lib/agent-format";
import { isApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import type { WorkflowDetail } from "@/lib/types";
import { isWorkflowTerminal, progressPercent } from "@/lib/workflow-state";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";
import { LiveIndicator, ProviderBadge, WorkflowStatusBadge } from "./badges";
import { IntentSummary } from "./intent-summary";
import { ReportView } from "./report-view";
import { StageStepper } from "./stage-stepper";
import { TaskGraph } from "./task-graph";

function Header({
  workflow,
  liveState,
}: {
  workflow: WorkflowDetail;
  liveState: Parameters<typeof LiveIndicator>[0]["state"];
}) {
  const cancel = useCancelWorkflow();
  const terminal = isWorkflowTerminal(workflow.status);
  const duration = elapsedMs(workflow.started_at, workflow.completed_at);
  return (
    <div className="grid gap-4 pb-6">
      <Link
        href="/agents"
        className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <Icon name="chevronLeft" /> Agent Activity
      </Link>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="grid gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">{workflow.title || "Job search workflow"}</h1>
          <div className="flex flex-wrap items-center gap-1.5">
            <WorkflowStatusBadge status={workflow.status} />
            <ProviderBadge provider={workflow.provider} />
            <LiveIndicator state={liveState} />
          </div>
          <blockquote className="max-w-2xl border-l-2 border-border pl-3 text-sm text-muted-foreground whitespace-pre-wrap">
            {workflow.user_message}
          </blockquote>
        </div>
        <div className="flex flex-wrap gap-2">
          {workflow.conversation_id ? (
            <Link
              href={`/assistant?c=${encodeURIComponent(workflow.conversation_id)}`}
              className={buttonClasses("outline", "sm")}
            >
              <Icon name="assistant" /> Conversation
            </Link>
          ) : null}
          {!terminal ? (
            <Button
              size="sm"
              variant="outline"
              loading={cancel.isPending}
              onClick={() => cancel.mutate(workflow.id)}
            >
              <Icon name="stop" /> Cancel workflow
            </Button>
          ) : null}
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-xs text-muted-foreground">Created</dt>
          <dd>{formatDateTime(workflow.created_at)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Finished</dt>
          <dd>
            {workflow.completed_at ? formatDateTime(workflow.completed_at) : terminal ? "—" : "Still running"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">{terminal ? "Took" : "Running for"}</dt>
          <dd>{formatDuration(duration)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">AI usage</dt>
          <dd>{costSummary(workflow.cost)}</dd>
        </div>
      </dl>
      <MutationError error={cancel.error} title="Could not cancel" />
      {workflow.error ? (
        <Alert tone="danger" title="The workflow stopped with an error" live="polite">
          <p>{workflow.error.message}</p>
          <p className="mt-1 text-xs text-muted-foreground">Error code: {workflow.error.code}</p>
        </Alert>
      ) : null}
    </div>
  );
}

export function WorkflowDetailView({ id }: { id: string }) {
  const workflow = useWorkflowLive(id);

  if (workflow.isPending) {
    return (
      <div className="mx-auto grid max-w-7xl gap-4" role="status" aria-label="Loading workflow">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-6 w-1/3" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (workflow.isError) {
    if (isApiError(workflow.error) && workflow.error.status === 404) {
      return (
        <div className="mx-auto max-w-xl">
          <EmptyState
            title="Workflow not found"
            description="It may belong to another account or have been deleted."
            action={
              <Link href="/agents" className={buttonClasses("outline")}>
                Back to Agent Activity
              </Link>
            }
          />
        </div>
      );
    }
    return (
      <div className="mx-auto max-w-3xl">
        <ErrorState
          error={workflow.error}
          title="Could not load this workflow"
          onRetry={() => workflow.refetch()}
        />
      </div>
    );
  }

  const data = workflow.data;
  const terminal = isWorkflowTerminal(data.status);
  return (
    <div className="mx-auto max-w-7xl">
      <Header workflow={data} liveState={workflow.liveState} />
      <div className="grid gap-6">
        <div className="grid gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <Card>
            <CardHeader>
              <CardTitle>Stages</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4">
              <div className="grid gap-1.5">
                <div className="flex justify-between text-xs text-muted-foreground">
                  <span>Progress</span>
                  <span className="tabular-nums">
                    {data.progress.total
                      ? `${data.progress.completed} of ${data.progress.total}`
                      : "Planning…"}
                  </span>
                </div>
                <Progress value={terminal ? 100 : progressPercent(data.progress)} label="Workflow progress" />
              </div>
              <StageStepper stages={data.stages} laterPhase={laterPhase(data.report?.skipped_outcomes)} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Request</CardTitle>
            </CardHeader>
            <CardContent>
              <IntentSummary intent={data.intent} source={data.intent_source} />
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Tasks</CardTitle>
            <p className="text-sm text-muted-foreground">
              Each card is one agent step. Arrows show which steps had to finish first. Summaries only; the
              agents’ internal reasoning is not shown.
            </p>
          </CardHeader>
          <CardContent>
            <TaskGraph stages={data.stages} tasks={data.tasks} />
          </CardContent>
        </Card>

        {data.report ? (
          <ReportView workflow={data} report={data.report} />
        ) : (
          <EmptyState
            icon={<Icon name="info" />}
            title={
              terminal ? "No report for this workflow" : "The report appears here when the workflow finishes"
            }
            description={
              terminal
                ? "The workflow ended before a report could be compiled."
                : "Stages and tasks above update live while the agents work."
            }
          />
        )}
      </div>
    </div>
  );
}
