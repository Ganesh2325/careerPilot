"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { useDashboard } from "@/hooks/dashboard";
import {
  EXTRACTION_STATUS_LABELS,
  extractionTone,
  formatDateTime,
  humanize,
  relativeTime,
} from "@/lib/format";
import type { DashboardSummary } from "@/lib/types";

import { useAuth } from "../providers/auth-provider";
import { PageHeader } from "../common/page-header";
import { AgentWorkflowsCard } from "./agent-workflows-card";
import { ErrorState } from "../common/query-state";
import { Badge } from "../ui/badge";
import { buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";

const PIPELINE_LABELS: Record<string, string> = {
  jobs_discovered: "Jobs discovered",
  relevant_opportunities: "Relevant opportunities",
  shortlisted: "Shortlisted",
  applications_prepared: "Applications prepared",
  awaiting_approval: "Awaiting your approval",
  submitted: "Submitted",
  interviews: "Interviews",
  upcoming_follow_ups: "Upcoming follow-ups",
};

const PIPELINE_LINKS: Record<string, string> = {
  awaiting_approval: "/applications?status=awaiting_approval",
  submitted: "/applications?status=submitted",
};

const EXPERIENCE_LABELS: Record<string, string> = {
  fresher: "Fresher",
  early_career: "Early career",
  mid_level: "Mid level",
  senior: "Senior",
};

function Stat({ label, value, children }: { label: string; value?: string | number; children?: ReactNode }) {
  return (
    <div className="grid gap-1">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="flex items-center gap-2 text-xl font-semibold tabular-nums">
        {value}
        {children}
      </dd>
    </div>
  );
}

function ProfileCard({ data }: { data: DashboardSummary }) {
  const { profile } = data;
  const step = Math.min(9, Math.max(1, profile.onboarding_step));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Profile status</CardTitle>
        <CardDescription>Your account and onboarding progress.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <dl className="grid grid-cols-2 gap-4">
          <Stat label="Email">
            {profile.email_verified ? (
              <Badge tone="success">Verified</Badge>
            ) : (
              <Badge tone="warning">Not verified</Badge>
            )}
          </Stat>
          <Stat
            label="Experience level"
            value={
              profile.experience_level
                ? (EXPERIENCE_LABELS[profile.experience_level] ?? humanize(profile.experience_level))
                : "Not set"
            }
          />
          <Stat label="Profile version" value={profile.profile_version} />
          <Stat label="Search profiles" value={data.search_profiles} />
        </dl>
        {profile.onboarding_completed ? (
          <p className="flex items-center gap-2 text-sm text-success">
            <Icon name="check" /> Onboarding complete
          </p>
        ) : (
          <div className="grid gap-2">
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Onboarding: step {step} of 9</span>
              <Link href="/onboarding" className="font-medium text-primary hover:underline">
                Continue
              </Link>
            </div>
            <Progress value={((step - 1) / 8) * 100} label="Onboarding progress" />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function ResumeCard({ data }: { data: DashboardSummary }) {
  const status = data.resumes.latest_extraction_status;
  const { facts } = data;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Resume and profile items</CardTitle>
        <CardDescription>What CareerPilot found in your resumes.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <dl className="grid grid-cols-3 gap-4">
          <Stat label="Resumes" value={data.resumes.count} />
          <Stat label="Tailored resumes" value={data.resumes.tailored ?? 0} />
          <Stat label="Latest analysis">
            {status ? (
              <Badge tone={extractionTone(status)}>{EXTRACTION_STATUS_LABELS[status]}</Badge>
            ) : (
              <span className="text-sm font-normal text-muted-foreground">No resume yet</span>
            )}
          </Stat>
        </dl>
        <dl className="grid grid-cols-3 gap-3 rounded-lg bg-muted p-3">
          <Stat label="Needs review" value={facts.unverified} />
          <Stat label="Verified" value={facts.verified} />
          <Stat label="Rejected" value={facts.rejected} />
        </dl>
        <div className="flex flex-wrap gap-2">
          <Link href="/resumes" className={buttonClasses("outline", "sm")}>
            Open Resume Studio
          </Link>
          {(data.resumes.tailored ?? 0) > 0 ? (
            <Link href="/resumes?tab=tailored" className={buttonClasses("outline", "sm")}>
              Tailored resumes
            </Link>
          ) : null}
          {facts.unverified > 0 ? (
            <Link href="/profile/review" className={buttonClasses("primary", "sm")}>
              Review {facts.unverified} items
            </Link>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

function PipelineCard({ data }: { data: DashboardSummary }) {
  const entries = Object.entries(data.pipeline);
  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle>Pipeline</CardTitle>
        <CardDescription>Counts appear as each stage starts being tracked.</CardDescription>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {entries.map(([key, metric]) => (
            <div key={key} className="rounded-lg border border-border p-3">
              <dt className="text-xs font-medium text-muted-foreground">
                {PIPELINE_LABELS[key] ?? humanize(key)}
              </dt>
              <dd className="mt-1">
                {metric.tracked && metric.value !== null ? (
                  PIPELINE_LINKS[key] ? (
                    <Link
                      href={PIPELINE_LINKS[key]}
                      aria-label={`${metric.value}: view ${PIPELINE_LABELS[key]} applications`}
                      className="text-xl font-semibold text-primary tabular-nums underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                    >
                      {metric.value}
                    </Link>
                  ) : (
                    <span className="text-xl font-semibold tabular-nums">{metric.value}</span>
                  )
                ) : (
                  <span className="text-sm text-muted-foreground">Not tracked yet</span>
                )}
              </dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}

function NextActions({ data }: { data: DashboardSummary }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Next actions</CardTitle>
      </CardHeader>
      <CardContent>
        {data.next_actions.length === 0 ? (
          <EmptyState
            title="You are all caught up"
            description="There is nothing that needs your attention right now."
            icon={<Icon name="check" />}
          />
        ) : (
          <ul className="grid gap-2">
            {data.next_actions.map((action) => (
              <li key={action.code}>
                <Link
                  href={action.href}
                  className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5 text-sm font-medium hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
                >
                  {action.title}
                  <Icon name="chevronRight" className="text-muted-foreground" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function RecentActivity({ data }: { data: DashboardSummary }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent activity</CardTitle>
      </CardHeader>
      <CardContent>
        {data.recent_activity.length === 0 ? (
          <EmptyState
            title="No activity yet"
            description="Uploads, reviews, and setting changes will show here."
          />
        ) : (
          <ol className="grid gap-3">
            {data.recent_activity.map((item, index) => (
              <li
                key={`${item.action}-${item.created_at}-${index}`}
                className="flex items-center justify-between gap-3 text-sm"
              >
                <span>{item.label}</span>
                <time
                  dateTime={item.created_at}
                  title={formatDateTime(item.created_at)}
                  className="shrink-0 text-xs text-muted-foreground"
                >
                  {relativeTime(item.created_at) ?? formatDateTime(item.created_at)}
                </time>
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}

export function DashboardView() {
  const { user } = useAuth();
  const summary = useDashboard();
  const firstName = user?.full_name.trim().split(/\s+/)[0];

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title={firstName ? `Welcome back, ${firstName}` : "Dashboard"}
        description="Where your job search stands today."
        actions={
          <Link href="/assistant" className={buttonClasses("primary")}>
            <Icon name="assistant" /> Ask the assistant
          </Link>
        }
      />
      {summary.isPending ? (
        <div role="status" aria-label="Loading dashboard" className="grid gap-4 lg:grid-cols-2">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-56" />
          ))}
        </div>
      ) : summary.isError ? (
        <ErrorState error={summary.error} onRetry={() => summary.refetch()} retrying={summary.isFetching} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <ProfileCard data={summary.data} />
          <ResumeCard data={summary.data} />
          <PipelineCard data={summary.data} />
          <AgentWorkflowsCard />
          <NextActions data={summary.data} />
          <RecentActivity data={summary.data} />
        </div>
      )}
    </div>
  );
}
