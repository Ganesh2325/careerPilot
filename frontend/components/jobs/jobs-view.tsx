"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { useJobs, useSearchRuns } from "@/hooks/jobs";
import { isSearchRunTerminal } from "@/lib/format";
import {
  activeFilterCount,
  JOB_PAGE_SIZE,
  pageCount,
  parseJobFilters,
  serializeJobFilters,
  updateFilters,
  type JobFilters,
} from "@/lib/job-filters";

import { PageHeader } from "../common/page-header";
import { ErrorState } from "../common/query-state";
import { Button } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { SkeletonList } from "../ui/skeleton";
import { Spinner } from "../ui/spinner";
import { FilterBar } from "./filter-bar";
import { ImportUrlDialog } from "./import-url-dialog";
import { JobCard } from "./job-card";
import { ManualJobDialog } from "./manual-job-dialog";
import { RunSearchDialog } from "./run-search-dialog";
import { SearchRunPanel } from "./search-run-panel";

type DialogName = "search" | "import" | "manual" | null;

export function JobsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const filters = useMemo(() => parseJobFilters(params), [params]);
  const jobs = useJobs(filters);
  const runs = useSearchRuns();
  const [dialog, setDialog] = useState<DialogName>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const resumedRun = useRef(false);
  const listTop = useRef<HTMLDivElement>(null);

  // If a search is still running from earlier, show its live status.
  useEffect(() => {
    if (resumedRun.current || !runs.data) return;
    resumedRun.current = true;
    const latest = runs.data.results[0];
    if (latest && !isSearchRunTerminal(latest.status)) setRunId((current) => current ?? latest.id);
  }, [runs.data]);

  function update(patch: Partial<JobFilters>) {
    const query = serializeJobFilters(updateFilters(filters, patch));
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  function goToPage(page: number) {
    update({ page });
    listTop.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  const total = jobs.data?.count ?? 0;
  const pages = pageCount(total);
  const first = total ? (filters.page - 1) * JOB_PAGE_SIZE + 1 : 0;
  const last = Math.min(total, filters.page * JOB_PAGE_SIZE);
  const updating = jobs.isFetching && jobs.isPlaceholderData;

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Discover Jobs"
        description="Jobs from your sources, with where each one came from and how fresh it is."
        actions={
          <>
            <Button variant="outline" onClick={() => setDialog("manual")}>
              <Icon name="plus" /> Add manually
            </Button>
            <Button variant="outline" onClick={() => setDialog("import")}>
              <Icon name="link" /> Import from URL
            </Button>
            <Button onClick={() => setDialog("search")}>
              <Icon name="search" /> Run search
            </Button>
          </>
        }
      />
      <div className="grid gap-4">
        {runId ? <SearchRunPanel key={runId} runId={runId} onDismiss={() => setRunId(null)} /> : null}
        <FilterBar
          key={`${filters.q}|${filters.location}|${filters.company}`}
          filters={filters}
          onChange={update}
        />

        <div
          ref={listTop}
          className="flex min-h-6 scroll-mt-20 flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground"
        >
          <p role="status" aria-live="polite">
            {jobs.isSuccess ? (total ? `Showing ${first}–${last} of ${total} jobs` : "No jobs") : null}
          </p>
          {updating ? (
            <span className="inline-flex items-center gap-2">
              <Spinner size="sm" label="" /> Updating…
            </span>
          ) : null}
        </div>

        {jobs.isPending ? (
          <SkeletonList rows={4} label="Loading jobs" />
        ) : jobs.isError ? (
          <ErrorState
            error={jobs.error}
            title="Could not load jobs"
            onRetry={() => jobs.refetch()}
            retrying={jobs.isFetching}
          />
        ) : jobs.data.results.length === 0 ? (
          activeFilterCount(filters) ? (
            <EmptyState
              icon={<Icon name="search" />}
              title="No jobs match these filters"
              description="Try fewer filters, or run a new search."
              action={
                <Button
                  variant="outline"
                  onClick={() =>
                    update({
                      q: "",
                      company: "",
                      location: "",
                      work_mode: [],
                      source: "",
                      freshness_days: null,
                      min_score: null,
                      status: null,
                      user_state: null,
                      include_rejected: false,
                    })
                  }
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={<Icon name="jobs" />}
              title="No jobs yet"
              description="Run a search across your sources, import a posting by URL, or add one yourself."
              action={<Button onClick={() => setDialog("search")}>Run search</Button>}
            />
          )
        ) : (
          <div className={updating ? "opacity-70 motion-safe:transition-opacity" : undefined}>
            <ul className="grid gap-3">
              {jobs.data.results.map((job) => (
                <li key={job.id}>
                  <JobCard job={job} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {jobs.isSuccess && pages > 1 ? (
          <nav aria-label="Job pages" className="flex items-center justify-between gap-3 pt-2 text-sm">
            <Button
              variant="outline"
              size="sm"
              disabled={filters.page <= 1 || updating}
              onClick={() => goToPage(filters.page - 1)}
            >
              <Icon name="chevronLeft" /> Previous
            </Button>
            <span className="text-muted-foreground">
              Page {filters.page} of {pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={!jobs.data.next || updating}
              onClick={() => goToPage(filters.page + 1)}
            >
              Next <Icon name="chevronRight" />
            </Button>
          </nav>
        ) : null}
      </div>

      {dialog === "search" ? (
        <RunSearchDialog open onClose={() => setDialog(null)} onStarted={(run) => setRunId(run.id)} />
      ) : null}
      {dialog === "import" ? <ImportUrlDialog open onClose={() => setDialog(null)} /> : null}
      {dialog === "manual" ? <ManualJobDialog open onClose={() => setDialog(null)} /> : null}
    </div>
  );
}
