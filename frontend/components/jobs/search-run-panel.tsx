"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { useJobSources, useSearchRun } from "@/hooks/jobs";
import {
  formatDateTime,
  humanize,
  isSearchRunTerminal,
  SEARCH_RUN_STATUS_LABELS,
  searchRunTone,
} from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";

import { ErrorState } from "../common/query-state";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";
import { Spinner } from "../ui/spinner";

const SOURCE_TONE = { completed: "success", failed: "danger", skipped: "neutral" } as const;

/** Live status of a search run, polled every 2 s until it finishes. */
export function SearchRunPanel({ runId, onDismiss }: { runId: string; onDismiss: () => void }) {
  const run = useSearchRun(runId);
  const sources = useJobSources();
  const qc = useQueryClient();
  const refreshed = useRef(false);
  const status = run.data?.status;
  const done = status ? isSearchRunTerminal(status) : false;
  const names = new Map((sources.data ?? []).map((s) => [s.key, s.name]));

  // When the run finishes, load the new jobs once.
  useEffect(() => {
    if (done && !refreshed.current) {
      refreshed.current = true;
      void qc.invalidateQueries({ queryKey: [...queryKeys.jobs, "list"] });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
      void qc.invalidateQueries({ queryKey: queryKeys.searchRuns, exact: true });
    }
  }, [done, qc]);

  if (run.isPending) return <Skeleton className="h-28" />;
  if (run.isError)
    return (
      <ErrorState error={run.error} title="Could not load the search status" onRetry={() => run.refetch()} />
    );
  const r = run.data;

  return (
    <section
      aria-labelledby={`run-${r.id}`}
      className="grid gap-3 rounded-xl border border-border bg-card p-4"
    >
      <div className="flex flex-wrap items-center gap-3">
        <h2 id={`run-${r.id}`} className="text-sm font-semibold">
          Job search
        </h2>
        <Badge tone={searchRunTone(r.status)}>
          {!done ? <Spinner size="sm" label="" /> : null}
          {SEARCH_RUN_STATUS_LABELS[r.status]}
        </Badge>
        <span className="text-xs text-muted-foreground">
          {r.completed_at
            ? `Finished ${formatDateTime(r.completed_at)}`
            : `Started ${formatDateTime(r.started_at ?? r.created_at)}`}
        </span>
        <Button size="sm" variant="ghost" className="ml-auto" onClick={onDismiss}>
          {done ? "Dismiss" : "Hide"}
        </Button>
      </div>
      {!done ? <Progress value={null} label="Search in progress" /> : null}
      <p role="status" aria-live="polite" className="text-sm">
        {r.totals.fetched} fetched · {r.totals.new} new · {r.totals.updated} updated · {r.totals.duplicates}{" "}
        duplicates
      </p>
      {r.sources.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Results per source</caption>
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="py-1.5 pr-3 font-medium">
                  Source
                </th>
                <th scope="col" className="py-1.5 pr-3 font-medium">
                  Status
                </th>
                <th scope="col" className="py-1.5 pr-3 text-right font-medium">
                  Fetched
                </th>
                <th scope="col" className="py-1.5 pr-3 text-right font-medium">
                  New
                </th>
                <th scope="col" className="py-1.5 pr-3 text-right font-medium">
                  Duplicates
                </th>
              </tr>
            </thead>
            <tbody>
              {r.sources.map((s) => (
                <tr key={s.key} className="border-t border-border align-top">
                  <th scope="row" className="py-2 pr-3 font-medium">
                    {names.get(s.key) ?? s.key}
                    {s.error_message || s.error_code ? (
                      <p
                        className={
                          s.status === "failed"
                            ? "mt-0.5 text-xs font-normal text-danger"
                            : "mt-0.5 text-xs font-normal text-muted-foreground"
                        }
                      >
                        {s.error_message || humanize(s.error_code)}
                      </p>
                    ) : null}
                  </th>
                  <td className="py-2 pr-3">
                    <Badge tone={SOURCE_TONE[s.status]}>{humanize(s.status)}</Badge>
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums">{s.fetched}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{s.new}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{s.duplicates}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Waiting for sources to start…</p>
      )}
    </section>
  );
}
