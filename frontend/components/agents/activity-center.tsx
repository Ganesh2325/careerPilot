"use client";

import Link from "next/link";
import { useState } from "react";

import { useActivity, useAgentDefinitions, useRetryTask, useWorkflows } from "@/hooks/agent";
import { usePageVisible } from "@/hooks/visibility";
import {
  activityPollInterval,
  AGENT_STATUS_LABELS,
  agentStatusTone,
  costSummary,
  formatDuration,
  formatRate,
  WORKFLOW_STATUS_LABELS,
} from "@/lib/agent-format";
import { formatDateTime, relativeTime } from "@/lib/format";
import {
  WORKFLOW_STATUSES,
  type ActivityTask,
  type AgentActivityEntry,
  type AgentDefinition,
  type WorkflowStatus,
} from "@/lib/types";
import { progressPercent } from "@/lib/workflow-state";

import { PageHeader } from "../common/page-header";
import { ErrorState, MutationError } from "../common/query-state";
import { Badge } from "../ui/badge";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Progress } from "../ui/progress";
import { Select } from "../ui/select";
import { Skeleton, SkeletonList } from "../ui/skeleton";
import { AgentKindBadge, TaskStatusBadge, WorkflowStatusBadge } from "./badges";

interface AgentRow {
  name: string;
  definition: AgentDefinition | null;
  activity: AgentActivityEntry | null;
}

/** Definitions (GET agents/) joined with runtime state (GET activity/) by agent name. */
function joinAgents(
  definitions: readonly AgentDefinition[],
  activity: readonly AgentActivityEntry[],
): AgentRow[] {
  const rows = new Map<string, AgentRow>();
  for (const d of definitions) rows.set(d.name, { name: d.name, definition: d, activity: null });
  for (const a of activity) {
    const row = rows.get(a.name);
    if (row) row.activity = a;
    else rows.set(a.name, { name: a.name, definition: null, activity: a });
  }
  // Built agents first; ones still being built go last.
  return [...rows.values()].sort((a, b) => Number(isSoon(a)) - Number(isSoon(b)));
}

function WorkflowLink({ task }: { task: ActivityTask }) {
  if (!task.workflow_id) return <span className="text-muted-foreground">—</span>;
  return (
    <Link
      href={`/agents/workflows/${encodeURIComponent(task.workflow_id)}`}
      className="text-primary hover:underline"
    >
      Open
    </Link>
  );
}

function isSoon(row: AgentRow): boolean {
  return row.definition?.available === false;
}

function AgentCard({ row }: { row: AgentRow }) {
  const d = row.definition;
  const a = row.activity;
  const later = isSoon(row);
  const disabled = later || (d ? !d.enabled : false);
  const title = d?.title ?? a?.title ?? row.name;
  const kind = d?.kind ?? a?.kind;
  return (
    <li
      className={
        disabled
          ? "grid content-start gap-3 rounded-xl border border-dashed border-border bg-subtle p-4 text-muted-foreground"
          : "grid content-start gap-3 rounded-xl border border-border bg-card p-4"
      }
      aria-disabled={disabled || undefined}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="grid gap-0.5">
          <p className={disabled ? "font-medium" : "font-medium text-foreground"}>{title}</p>
          <p className="font-mono text-[11px] text-muted-foreground">{row.name}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {kind ? <AgentKindBadge kind={kind} /> : null}
          {later && d ? (
            <Badge tone="primary">Coming soon</Badge>
          ) : d && !d.enabled ? (
            <Badge>Disabled</Badge>
          ) : a ? (
            <Badge tone={agentStatusTone(a.status)}>{AGENT_STATUS_LABELS[a.status]}</Badge>
          ) : (
            <Badge>Idle</Badge>
          )}
        </div>
      </div>
      {d?.description ? <p className="text-sm">{d.description}</p> : null}
      {a?.current_task ? (
        <div className="grid gap-1 rounded-lg bg-accent/60 p-2.5 text-sm">
          <p className="text-xs font-medium text-accent-foreground">Working on</p>
          <p className="text-foreground">{a.current_task.title}</p>
          {a.current_task.summary ? (
            <p className="text-xs text-muted-foreground">{a.current_task.summary}</p>
          ) : null}
          {a.current_task.workflow_id ? (
            <Link
              href={`/agents/workflows/${encodeURIComponent(a.current_task.workflow_id)}`}
              className="text-xs text-primary hover:underline"
            >
              View workflow
            </Link>
          ) : null}
        </div>
      ) : null}
      {!later ? (
        <dl className="grid grid-cols-3 gap-2 text-sm">
          <div>
            <dt className="text-xs text-muted-foreground">Last run</dt>
            <dd title={a?.last_completed_at ? formatDateTime(a.last_completed_at) : undefined}>
              {a?.last_completed_at ? (relativeTime(a.last_completed_at) ?? "—") : "Never"}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Success (7 days)</dt>
            <dd className="tabular-nums">{formatRate(a?.success_rate_7d)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Runs (7 days)</dt>
            <dd className="tabular-nums">{a?.runs_7d ?? 0}</dd>
          </div>
        </dl>
      ) : null}
      {d ? (
        <div className="grid gap-1.5">
          <p className="text-xs text-muted-foreground">
            Timeout {d.timeout_s} s · up to {d.max_attempts} attempt{d.max_attempts === 1 ? "" : "s"}
          </p>
          {d.permissions.length ? (
            <ul className="flex flex-wrap gap-1" aria-label={`${title} permissions`}>
              {d.permissions.map((p) => (
                <li
                  key={p}
                  className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground"
                >
                  {p}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">No tool permissions.</p>
          )}
        </div>
      ) : null}
    </li>
  );
}

function RecentTasks({ tasks }: { tasks: readonly ActivityTask[] }) {
  const retry = useRetryTask();
  if (tasks.length === 0) {
    return (
      <EmptyState
        title="No agent tasks yet"
        description="Tasks appear here when the assistant runs a workflow."
      />
    );
  }
  return (
    <div className="grid gap-2">
      <MutationError error={retry.error} title="Could not retry the task" />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[48rem] text-left text-sm">
          <thead className="text-xs text-muted-foreground">
            <tr className="border-b border-border">
              <th scope="col" className="py-2 pr-3 font-medium">
                Agent
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                Task
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                Workflow
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                Status
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                Duration
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                Error
              </th>
              <th scope="col" className="py-2 font-medium">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {tasks.map((task) => (
              <tr key={task.id} className="border-b border-border align-top last:border-0">
                <td className="py-2 pr-3">{task.agent_title}</td>
                <td className="py-2 pr-3">
                  <span className="font-medium">{task.title}</span>
                  {task.summary ? (
                    <span className="block text-xs text-muted-foreground">{task.summary}</span>
                  ) : null}
                </td>
                <td className="py-2 pr-3">
                  <WorkflowLink task={task} />
                </td>
                <td className="py-2 pr-3">
                  <TaskStatusBadge status={task.status} />
                </td>
                <td className="py-2 pr-3 tabular-nums">{formatDuration(task.duration_ms)}</td>
                <td className="py-2 pr-3 text-xs text-danger">{task.error?.message ?? ""}</td>
                <td className="py-2">
                  {task.status === "failed" ? (
                    <Button
                      size="sm"
                      variant="outline"
                      loading={retry.isPending && retry.variables === task.id}
                      disabled={retry.isPending}
                      onClick={() => retry.mutate(task.id)}
                    >
                      Retry
                    </Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function WorkflowHistory() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<WorkflowStatus | "">("");
  const workflows = useWorkflows({ page, status: status || undefined });
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-end justify-between gap-3">
        <div className="grid gap-1">
          <CardTitle>Workflow history</CardTitle>
          <CardDescription>Every request the assistant turned into a workflow.</CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="workflow-status-filter" className="text-sm text-muted-foreground">
            Status
          </label>
          <Select
            id="workflow-status-filter"
            className="h-9 w-auto"
            value={status}
            onChange={(e) => {
              const value = e.target.value;
              setStatus(
                (WORKFLOW_STATUSES as readonly string[]).includes(value) ? (value as WorkflowStatus) : "",
              );
              setPage(1);
            }}
          >
            <option value="">All</option>
            {WORKFLOW_STATUSES.map((s) => (
              <option key={s} value={s}>
                {WORKFLOW_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        </div>
      </CardHeader>
      <CardContent className="grid gap-3">
        {workflows.isPending ? (
          <SkeletonList rows={3} label="Loading workflows" />
        ) : workflows.isError ? (
          <ErrorState
            error={workflows.error}
            onRetry={() => workflows.refetch()}
            retrying={workflows.isFetching}
          />
        ) : workflows.data.results.length === 0 ? (
          <EmptyState
            title={status ? "No workflows with this status" : "No workflows yet"}
            description={status ? "Choose another status." : "Ask the assistant for jobs to start one."}
            action={
              status ? null : (
                <Link href="/assistant" className={buttonClasses("outline", "sm")}>
                  Ask the assistant
                </Link>
              )
            }
          />
        ) : (
          <>
            <ul className="grid gap-2">
              {workflows.data.results.map((w) => (
                <li key={w.id}>
                  <Link
                    href={`/agents/workflows/${encodeURIComponent(w.id)}`}
                    className="grid gap-2 rounded-lg border border-border p-3 hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring sm:grid-cols-[minmax(0,1fr)_12rem] sm:items-center"
                  >
                    <span className="grid min-w-0 gap-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="truncate font-medium">{w.title || w.user_message}</span>
                        <WorkflowStatusBadge status={w.status} />
                        {w.provider.is_mock ? <Badge tone="warning">Mock AI</Badge> : null}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        {formatDateTime(w.created_at)} · {costSummary(w.cost)}
                      </span>
                    </span>
                    <span className="grid gap-1">
                      <Progress
                        value={progressPercent(w.progress)}
                        label={`Progress of ${w.title || "workflow"}`}
                      />
                      <span className="text-right text-xs text-muted-foreground tabular-nums">
                        {w.progress.completed}/{w.progress.total}
                      </span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
            {workflows.data.previous || workflows.data.next ? (
              <nav aria-label="Workflow pages" className="flex items-center justify-between gap-3 text-sm">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!workflows.data.previous || workflows.isFetching}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <Icon name="chevronLeft" /> Previous
                </Button>
                <span className="text-muted-foreground">Page {page}</span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!workflows.data.next || workflows.isFetching}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next <Icon name="chevronRight" />
                </Button>
              </nav>
            ) : null}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function ActivityCenter() {
  const visible = usePageVisible();
  const activity = useActivity(visible);
  const definitions = useAgentDefinitions();
  const running = activity.data?.workflows_running ?? 0;
  const interval = activityPollInterval(running, visible);
  const rows = joinAgents(definitions.data ?? [], activity.data?.agents ?? []);

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        title="Agent Activity"
        description="What each CareerPilot agent is doing, what it did, and how it went. Summaries only; agents' internal reasoning is not shown."
        actions={
          <>
            <Link href="/agents/settings" className={buttonClasses("outline")}>
              <Icon name="settings" /> Orchestrator settings
            </Link>
            <Link href="/assistant" className={buttonClasses("primary")}>
              <Icon name="assistant" /> Ask the assistant
            </Link>
          </>
        }
      />
      <div className="grid gap-6">
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-4 pt-5">
            <div className="flex items-center gap-3">
              <span
                aria-hidden="true"
                className={
                  running
                    ? "h-3 w-3 rounded-full bg-primary motion-safe:animate-pulse"
                    : "h-3 w-3 rounded-full bg-border"
                }
              />
              <div className="grid">
                <p className="text-sm font-semibold" role="status">
                  {activity.isPending
                    ? "Checking the orchestrator…"
                    : running
                      ? `${running} workflow${running === 1 ? "" : "s"} running`
                      : "The orchestrator is idle"}
                </p>
                <p className="text-xs text-muted-foreground">
                  {interval === false
                    ? "Updates paused while this tab is hidden"
                    : `Refreshing every ${interval / 1000} s`}
                </p>
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              loading={activity.isFetching && !activity.isPending}
              onClick={() => activity.refetch()}
            >
              <Icon name="refresh" /> Refresh
            </Button>
          </CardContent>
        </Card>

        {activity.isError ? (
          <ErrorState
            error={activity.error}
            title="Could not load agent activity"
            onRetry={() => activity.refetch()}
          />
        ) : null}

        <section aria-labelledby="agents-heading" className="grid gap-3">
          <h2 id="agents-heading" className="text-base font-semibold tracking-tight">
            Agents
          </h2>
          {definitions.isPending && activity.isPending ? (
            <div
              role="status"
              aria-label="Loading agents"
              className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3"
            >
              {Array.from({ length: 6 }, (_, i) => (
                <Skeleton key={i} className="h-44" />
              ))}
            </div>
          ) : definitions.isError ? (
            <ErrorState
              error={definitions.error}
              title="Could not load agents"
              onRetry={() => definitions.refetch()}
            />
          ) : rows.length === 0 ? (
            <EmptyState title="No agents registered" description="The server did not report any agents." />
          ) : (
            <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {rows.map((row) => (
                <AgentCard key={row.name} row={row} />
              ))}
            </ul>
          )}
        </section>

        <Card>
          <CardHeader>
            <CardTitle>Recent tasks</CardTitle>
          </CardHeader>
          <CardContent>
            {activity.isPending ? (
              <SkeletonList rows={3} label="Loading tasks" />
            ) : activity.data ? (
              <RecentTasks tasks={activity.data.recent_tasks} />
            ) : null}
          </CardContent>
        </Card>

        <WorkflowHistory />
      </div>
    </div>
  );
}
