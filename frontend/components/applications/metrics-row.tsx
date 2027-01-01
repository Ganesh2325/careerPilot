"use client";

import { useApplicationMetrics } from "@/hooks/applications";
import { metricValues } from "@/lib/applications";

import { ErrorState } from "../common/query-state";
import { Skeleton } from "../ui/skeleton";

export function MetricsRow() {
  const metrics = useApplicationMetrics();
  if (metrics.isPending) {
    return (
      <div role="status" aria-label="Loading application counts">
        <Skeleton className="h-20" />
      </div>
    );
  }
  if (metrics.isError) {
    return (
      <ErrorState error={metrics.error} title="Could not load counts" onRetry={() => metrics.refetch()} />
    );
  }
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
      {metricValues(metrics.data).map((metric) => (
        <div key={metric.label} className="rounded-lg border border-border bg-card p-3">
          <dt className="text-xs font-medium text-muted-foreground">{metric.label}</dt>
          <dd className="mt-1 text-xl font-semibold tabular-nums">{metric.value}</dd>
        </div>
      ))}
    </dl>
  );
}
