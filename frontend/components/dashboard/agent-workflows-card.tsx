"use client";

import Link from "next/link";

import { useWorkflows } from "@/hooks/agent";
import { formatDateTime, relativeTime } from "@/lib/format";

import { WorkflowStatusBadge } from "../agents/badges";
import { ErrorState } from "../common/query-state";
import { buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { SkeletonList } from "../ui/skeleton";

/** The last three assistant workflows with their status. */
export function AgentWorkflowsCard() {
  const workflows = useWorkflows({ page: 1 });
  const recent = workflows.data?.results.slice(0, 3) ?? [];
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <CardTitle>Recent agent workflows</CardTitle>
          <CardDescription>Requests the assistant is working on or has finished.</CardDescription>
        </div>
        <Link href="/agents" className="text-sm font-medium text-primary hover:underline">
          All activity
        </Link>
      </CardHeader>
      <CardContent>
        {workflows.isPending ? (
          <SkeletonList rows={2} label="Loading workflows" />
        ) : workflows.isError ? (
          <ErrorState
            error={workflows.error}
            onRetry={() => workflows.refetch()}
            retrying={workflows.isFetching}
          />
        ) : recent.length === 0 ? (
          <EmptyState
            icon={<Icon name="assistant" />}
            title="No workflows yet"
            description="Ask the assistant for jobs and it will search, compare them with your profile, and report back."
            action={
              <Link href="/assistant" className={buttonClasses("primary", "sm")}>
                Ask the assistant
              </Link>
            }
          />
        ) : (
          <ul className="grid gap-2">
            {recent.map((w) => (
              <li key={w.id}>
                <Link
                  href={`/agents/workflows/${encodeURIComponent(w.id)}`}
                  className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5 text-sm hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
                >
                  <span className="grid min-w-0 gap-0.5">
                    <span className="truncate font-medium">{w.title || w.user_message}</span>
                    <time
                      dateTime={w.created_at}
                      title={formatDateTime(w.created_at)}
                      className="text-xs text-muted-foreground"
                    >
                      {relativeTime(w.created_at) ?? formatDateTime(w.created_at)}
                    </time>
                  </span>
                  <WorkflowStatusBadge status={w.status} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
