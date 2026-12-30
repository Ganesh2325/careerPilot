"use client";

import Link from "next/link";

import { useWorkflow } from "@/hooks/agent";
import { useDashboard } from "@/hooks/dashboard";
import { useSearchProfiles } from "@/hooks/preferences";
import { contextProfile } from "@/lib/assistant";
import { humanize } from "@/lib/format";
import type { AgentTask } from "@/lib/types";
import { isTaskActive } from "@/lib/workflow-state";

import { TaskStatusBadge } from "../agents/badges";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Skeleton } from "../ui/skeleton";

function ProfileContext() {
  const profiles = useSearchProfiles();
  const dashboard = useDashboard();
  const profile = profiles.data ? contextProfile(profiles.data.results) : null;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">Your preferences</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 text-sm">
        {profiles.isPending ? (
          <Skeleton className="h-16" />
        ) : profile ? (
          <div className="grid gap-1.5">
            <p className="font-medium">
              {profile.name}
              {profile.is_default ? (
                <span className="font-normal text-muted-foreground"> · default</span>
              ) : null}
            </p>
            <dl className="grid gap-1 text-xs">
              {profile.target_titles.length ? (
                <div>
                  <dt className="inline text-muted-foreground">Roles: </dt>
                  <dd className="inline">{profile.target_titles.join(", ")}</dd>
                </div>
              ) : null}
              {profile.locations.length ? (
                <div>
                  <dt className="inline text-muted-foreground">Locations: </dt>
                  <dd className="inline">{profile.locations.join(", ")}</dd>
                </div>
              ) : null}
              {profile.work_modes.length ? (
                <div>
                  <dt className="inline text-muted-foreground">Work modes: </dt>
                  <dd className="inline">{profile.work_modes.map(humanize).join(", ")}</dd>
                </div>
              ) : null}
              {profile.posting_freshness_days ? (
                <div>
                  <dt className="inline text-muted-foreground">Posted within: </dt>
                  <dd className="inline">{profile.posting_freshness_days} days</dd>
                </div>
              ) : null}
              {profile.required_skills.length ? (
                <div>
                  <dt className="inline text-muted-foreground">Required skills: </dt>
                  <dd className="inline">{profile.required_skills.slice(0, 8).join(", ")}</dd>
                </div>
              ) : null}
            </dl>
            <Link href="/profile/preferences" className="text-xs font-medium text-primary hover:underline">
              Edit preferences
            </Link>
          </div>
        ) : (
          <p className="text-muted-foreground">
            No search profile yet.{" "}
            <Link href="/profile/preferences" className="font-medium text-primary hover:underline">
              Create one
            </Link>{" "}
            so the assistant knows your targets.
          </p>
        )}
        {dashboard.data ? (
          <div className="grid gap-1.5 border-t border-border pt-3">
            <p className="text-xs font-medium text-muted-foreground">Profile facts the agents may use</p>
            <dl className="grid grid-cols-2 gap-2">
              <div>
                <dt className="text-xs text-muted-foreground">Verified</dt>
                <dd className="text-lg font-semibold tabular-nums">{dashboard.data.facts.verified}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted-foreground">Needs review</dt>
                <dd className="text-lg font-semibold tabular-nums">{dashboard.data.facts.unverified}</dd>
              </div>
            </dl>
            <p className="text-xs text-muted-foreground">Only verified facts are used for matching.</p>
            {dashboard.data.facts.unverified > 0 ? (
              <Link href="/profile/review" className="text-xs font-medium text-primary hover:underline">
                Review {dashboard.data.facts.unverified} items
              </Link>
            ) : null}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function sortForActivity(tasks: readonly AgentTask[]): AgentTask[] {
  const active = tasks.filter((t) => isTaskActive(t.status));
  const rest = tasks
    .filter((t) => !isTaskActive(t.status) && t.status !== "pending")
    .sort((a, b) => (b.completed_at ?? "").localeCompare(a.completed_at ?? ""));
  return [...active, ...rest].slice(0, 6);
}

function WorkflowActivity({ workflowId }: { workflowId: string | null }) {
  // Same cache entry as the live card in the thread, which keeps it current.
  const workflow = useWorkflow(workflowId);
  const tasks = workflow.data ? sortForActivity(workflow.data.tasks) : [];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">Agent activity</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        {!workflowId ? (
          <p className="text-muted-foreground">Agents start working when you send a request.</p>
        ) : workflow.isPending ? (
          <Skeleton className="h-24" />
        ) : tasks.length === 0 ? (
          <p className="text-muted-foreground">The orchestrator is planning the work.</p>
        ) : (
          <ul className="grid gap-2.5">
            {tasks.map((task) => (
              <li key={task.id} className="grid gap-1">
                <div className="flex items-start justify-between gap-2">
                  <span className="min-w-0">
                    <span className="block truncate text-xs text-muted-foreground">{task.agent_title}</span>
                    <span className="block font-medium leading-snug">{task.title}</span>
                  </span>
                  <TaskStatusBadge status={task.status} />
                </div>
                {task.summary ? <p className="text-xs text-muted-foreground">{task.summary}</p> : null}
              </li>
            ))}
          </ul>
        )}
        {workflowId ? (
          <Link
            href={`/agents/workflows/${encodeURIComponent(workflowId)}`}
            className="text-xs font-medium text-primary hover:underline"
          >
            All tasks and the task graph
          </Link>
        ) : null}
        <p className="text-xs text-muted-foreground">
          Summaries only; agents’ internal reasoning is not shown.
        </p>
      </CardContent>
    </Card>
  );
}

export function ContextPane({ workflowId }: { workflowId: string | null }) {
  return (
    <div className="grid content-start gap-4">
      <WorkflowActivity workflowId={workflowId} />
      <ProfileContext />
    </div>
  );
}
