"use client";

import { useState } from "react";

import { useExports, useRequestExport } from "@/hooks/account";
import { downloadExport } from "@/lib/api/account";
import { saveDownload } from "@/lib/browser";
import { formatDateTime, humanize } from "@/lib/format";
import type { DataExport } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { SkeletonList } from "../ui/skeleton";
import { Spinner } from "../ui/spinner";

const TONE = { pending: "info", completed: "success", failed: "danger" } as const;

export function ExportsPanel() {
  const exports = useExports();
  const request = useRequestExport();
  const [downloading, setDownloading] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<unknown>(null);

  async function download(item: DataExport) {
    setDownloading(item.id);
    setDownloadError(null);
    try {
      saveDownload(await downloadExport(item.id), "careerpilot-export.json");
    } catch (error) {
      setDownloadError(error);
    } finally {
      setDownloading(null);
    }
  }

  const hasPending = exports.data?.some((e) => e.status === "pending") ?? false;

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => request.mutate()} loading={request.isPending} disabled={hasPending}>
          Request a data export
        </Button>
        <p className="text-sm text-muted-foreground">A JSON file with everything stored about you.</p>
      </div>
      <MutationError error={request.error} title="Could not request an export" />
      <MutationError error={downloadError} title="Download failed" />
      {exports.isPending ? (
        <SkeletonList rows={2} label="Loading exports" />
      ) : exports.isError ? (
        <ErrorState error={exports.error} onRetry={() => exports.refetch()} />
      ) : exports.data.length === 0 ? (
        <EmptyState title="No exports yet" />
      ) : (
        <ul className="grid gap-1.5">
          {exports.data.map((item) => (
            <li
              key={item.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm"
            >
              <span className="flex items-center gap-2">
                <Badge tone={TONE[item.status]}>
                  {item.status === "pending" ? <Spinner size="sm" label="" /> : null}
                  {humanize(item.status)}
                </Badge>
                Requested {formatDateTime(item.created_at)}
                {item.status === "failed" && item.error_code ? (
                  <span className="text-danger">({humanize(item.error_code)})</span>
                ) : null}
              </span>
              {item.status === "completed" ? (
                <Button
                  size="sm"
                  variant="outline"
                  loading={downloading === item.id}
                  onClick={() => download(item)}
                >
                  Download
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
