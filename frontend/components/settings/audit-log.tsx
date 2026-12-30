"use client";

import { useState } from "react";

import { useAuditLog } from "@/hooks/account";
import { formatDateTime, humanize } from "@/lib/format";
import { pageCount } from "@/lib/job-filters";

import { ErrorState } from "../common/query-state";
import { Button } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { SkeletonList } from "../ui/skeleton";

const PAGE_SIZE = 25;

/** "auth.login" -> "Auth · Login". */
function actionLabel(action: string): string {
  return action
    .split(".")
    .map((part) => humanize(part))
    .join(" · ");
}

export function AuditLog() {
  const [page, setPage] = useState(1);
  const log = useAuditLog(page);
  if (log.isPending) return <SkeletonList rows={5} label="Loading activity" />;
  if (log.isError) return <ErrorState error={log.error} onRetry={() => log.refetch()} />;
  const pages = pageCount(log.data.count, PAGE_SIZE);
  if (!log.data.results.length) return <EmptyState title="No activity recorded yet" />;

  return (
    <div className="grid gap-3">
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Security and data events on your account</caption>
          <thead className="bg-muted text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">
                Event
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                Item
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                When
              </th>
            </tr>
          </thead>
          <tbody>
            {log.data.results.map((entry) => (
              <tr key={entry.id} className="border-t border-border">
                <td className="px-3 py-2">{actionLabel(entry.action)}</td>
                <td className="px-3 py-2 text-muted-foreground">
                  {entry.target_type ? humanize(entry.target_type) : "—"}
                </td>
                <td className="px-3 py-2 whitespace-nowrap text-muted-foreground">
                  <time dateTime={entry.created_at}>{formatDateTime(entry.created_at)}</time>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <nav aria-label="Activity pages" className="flex items-center justify-between text-sm">
        <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
          Previous
        </Button>
        <span className="text-muted-foreground">
          Page {page} of {pages}
        </span>
        <Button size="sm" variant="outline" disabled={!log.data.next} onClick={() => setPage((p) => p + 1)}>
          Next
        </Button>
      </nav>
    </div>
  );
}
