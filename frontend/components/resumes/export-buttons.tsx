"use client";

import { useId, useState } from "react";

import type { DownloadResult } from "@/lib/api/client";
import { saveDownload } from "@/lib/browser";
import { exportFileName } from "@/lib/generation";
import type { ExportFormat } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Icon } from "../ui/icons";

const FORMATS: ReadonlyArray<{ format: ExportFormat; label: string }> = [
  { format: "pdf", label: "Export PDF" },
  { format: "docx", label: "Export DOCX" },
];

/**
 * PDF and DOCX export. The file is fetched with the bearer token (client `download()`), saved
 * through a temporary object URL, and the URL is revoked right after (lib/browser.ts).
 */
export function ExportButtons({
  fetchFile,
  fileLabel,
  disabled = false,
  disabledReason,
}: {
  fetchFile: (format: ExportFormat) => Promise<DownloadResult>;
  /** Used for the fallback file name when the server sends none. */
  fileLabel: string;
  disabled?: boolean;
  disabledReason?: string;
}) {
  const [pending, setPending] = useState<ExportFormat | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [status, setStatus] = useState<string | null>(null);
  const reasonId = useId();

  async function run(format: ExportFormat) {
    setPending(format);
    setError(null);
    setStatus(null);
    try {
      saveDownload(await fetchFile(format), exportFileName(format, fileLabel));
      setStatus(`${format.toUpperCase()} download started.`);
    } catch (caught) {
      setError(caught);
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {FORMATS.map(({ format, label }) => (
          <Button
            key={format}
            variant="outline"
            size="sm"
            loading={pending === format}
            disabled={disabled || (pending !== null && pending !== format)}
            onClick={() => run(format)}
            aria-describedby={disabled && disabledReason ? reasonId : undefined}
          >
            <Icon name="download" /> {label}
          </Button>
        ))}
        <span role="status" className="text-xs text-muted-foreground">
          {status}
        </span>
      </div>
      {disabled && disabledReason ? (
        <p id={reasonId} className="text-xs text-muted-foreground">
          {disabledReason}
        </p>
      ) : null}
      <MutationError error={error} title="Export failed" />
    </div>
  );
}
