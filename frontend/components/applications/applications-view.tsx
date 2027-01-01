"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { useApplications } from "@/hooks/applications";
import {
  hasActiveFilters,
  pageSizeFor,
  parseApplicationFilters,
  serializeApplicationFilters,
  updateApplicationFilters,
  type ApplicationFilters,
} from "@/lib/applications";
import { pageCount } from "@/lib/job-filters";

import { PageHeader } from "../common/page-header";
import { ErrorState } from "../common/query-state";
import { Button, buttonClasses } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { SkeletonList } from "../ui/skeleton";
import { ApplicationCard } from "./application-card";
import { ApplicationFilterBar } from "./application-filters";
import { BoardView } from "./board-view";
import { MetricsRow } from "./metrics-row";

export function ApplicationsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const filters = parseApplicationFilters(params);
  const list = useApplications(filters);
  const total = list.data?.count ?? 0;
  const pages = pageCount(total, pageSizeFor(filters.view));

  function navigate(next: ApplicationFilters) {
    const query = serializeApplicationFilters(next);
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }
  const update = (patch: Partial<ApplicationFilters>) => navigate(updateApplicationFilters(filters, patch));
  const clear = () =>
    update({ status: [], q: "", location: "", source: "", min_score: null, created_after: "" });

  return (
    <div className="mx-auto grid max-w-7xl gap-4">
      <PageHeader
        title="My Applications"
        description="CareerPilot prepares applications. You review them and submit on the employer's site."
        actions={
          <div role="group" aria-label="View" className="flex gap-2">
            {(["board", "list"] as const).map((view) => (
              <Button
                key={view}
                size="sm"
                variant={filters.view === view ? "primary" : "outline"}
                aria-pressed={filters.view === view}
                onClick={() => update({ view })}
              >
                {view === "board" ? "Board" : "List"}
              </Button>
            ))}
          </div>
        }
      />
      <MetricsRow />
      <ApplicationFilterBar
        key={`${filters.q}|${filters.location}`}
        filters={filters}
        onChange={update}
        onClear={clear}
      />
      <p role="status" aria-live="polite" className="text-sm text-muted-foreground">
        {list.isSuccess ? `${total} application${total === 1 ? "" : "s"}` : null}
        {list.isSuccess && pages > 1 ? `, page ${filters.page} of ${pages}` : null}
      </p>
      {list.isPending ? (
        <SkeletonList rows={4} label="Loading applications" />
      ) : list.isError ? (
        <ErrorState
          error={list.error}
          title="Could not load applications"
          onRetry={() => (filters.page > 1 ? update({ page: 1 }) : void list.refetch())}
          retrying={list.isFetching}
        />
      ) : list.data.results.length === 0 ? (
        hasActiveFilters(filters) ? (
          <EmptyState
            title="No applications match these filters"
            action={
              <Button variant="outline" onClick={clear}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <EmptyState
            title="No applications yet"
            description="Open a job and choose Prepare application."
            action={
              <Link href="/jobs" className={buttonClasses("primary")}>
                Discover jobs
              </Link>
            }
          />
        )
      ) : filters.view === "board" ? (
        <BoardView applications={list.data.results} />
      ) : (
        <ul className="grid gap-3">
          {list.data.results.map((application) => (
            <li key={application.id}>
              <ApplicationCard application={application} />
            </li>
          ))}
        </ul>
      )}
      {list.isSuccess && pages > 1 ? (
        <nav aria-label="Application pages" className="flex items-center justify-between gap-3">
          <Button
            variant="outline"
            size="sm"
            disabled={filters.page <= 1 || list.isPlaceholderData}
            onClick={() => update({ page: filters.page - 1 })}
          >
            Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={!list.data.next || list.isPlaceholderData}
            onClick={() => update({ page: filters.page + 1 })}
          >
            Next
          </Button>
        </nav>
      ) : null}
    </div>
  );
}
