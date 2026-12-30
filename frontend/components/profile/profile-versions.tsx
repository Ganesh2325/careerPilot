"use client";

import { useProfileVersions } from "@/hooks/profile";
import { formatDateTime, humanize } from "@/lib/format";

import { ErrorState } from "../common/query-state";
import { EmptyState } from "../ui/empty-state";
import { SkeletonList } from "../ui/skeleton";

export function ProfileVersions() {
  const versions = useProfileVersions();
  if (versions.isPending) return <SkeletonList rows={2} label="Loading profile versions" />;
  if (versions.isError) return <ErrorState error={versions.error} onRetry={() => versions.refetch()} />;
  if (!versions.data.results.length) {
    return (
      <EmptyState
        title="No versions yet"
        description="A version is saved each time you verify or change profile items."
      />
    );
  }
  return (
    <ol className="grid gap-2">
      {versions.data.results.map((v) => (
        <li
          key={v.version}
          className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm"
        >
          <span>
            <span className="font-medium">Version {v.version}</span>
            <span className="text-muted-foreground"> · {humanize(v.reason)}</span>
          </span>
          <time dateTime={v.created_at} className="text-xs text-muted-foreground">
            {formatDateTime(v.created_at)}
          </time>
        </li>
      ))}
      {versions.data.count > versions.data.results.length ? (
        <li className="text-xs text-muted-foreground">
          Showing the latest {versions.data.results.length} of {versions.data.count} versions.
        </li>
      ) : null}
    </ol>
  );
}
