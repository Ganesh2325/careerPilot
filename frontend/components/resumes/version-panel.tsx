"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { useFacts } from "@/hooks/profile";
import { useReextract, useResumeVersion } from "@/hooks/resumes";
import { downloadResumeVersion } from "@/lib/api/resumes";
import { errorMessage } from "@/lib/api/errors";
import { saveDownload } from "@/lib/browser";
import { cn } from "@/lib/cn";
import { FACT_STATUS_LABELS, FACT_TYPE_LABELS, factSummary, sourceSpanLabel } from "@/lib/facts";
import { formatBytes, formatDateTime, humanize, isExtractionTerminal } from "@/lib/format";
import { isTailoredVersion, isVersionAnalyzing } from "@/lib/generation";
import { queryKeys } from "@/lib/query-keys";
import type { ExtractionStatus, Fact, SourceSpan } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../ui/card";
import { Skeleton } from "../ui/skeleton";
import { ExtractionBadge } from "./extraction-badge";
import { TextViewer } from "./text-viewer";

const STATUS_TONE = { unverified: "warning", verified: "success", rejected: "neutral" } as const;

function FactsFromVersion({
  facts,
  selected,
  onSelect,
}: {
  facts: Fact[];
  selected: string | null;
  onSelect: (fact: Fact) => void;
}) {
  if (!facts.length)
    return <p className="text-sm text-muted-foreground">No profile items came from this version.</p>;
  return (
    <ul className="grid max-h-[32rem] gap-1.5 overflow-auto pr-1">
      {facts.map((fact) => {
        const summary = factSummary(fact);
        const span = sourceSpanLabel(fact.source_span);
        return (
          <li key={fact.id}>
            <button
              type="button"
              disabled={!fact.source_span}
              aria-pressed={selected === fact.id}
              onClick={() => onSelect(fact)}
              className={cn(
                "grid w-full gap-0.5 rounded-lg border px-3 py-2 text-left text-sm motion-safe:transition-colors",
                "focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-default",
                selected === fact.id ? "border-primary bg-accent" : "border-border hover:bg-muted",
              )}
            >
              <span className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-muted-foreground">
                  {FACT_TYPE_LABELS[fact.fact_type].singular}
                </span>
                <Badge tone={STATUS_TONE[fact.status]}>{FACT_STATUS_LABELS[fact.status]}</Badge>
              </span>
              <span className="line-clamp-2 font-medium">{summary.title || "Untitled"}</span>
              {span ? <span className="text-xs text-muted-foreground">{span}</span> : null}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export function VersionPanel({ versionId }: { versionId: string }) {
  const version = useResumeVersion(versionId);
  const facts = useFacts();
  const reextract = useReextract();
  const qc = useQueryClient();
  const [highlight, setHighlight] = useState<{ id: string; span: SourceSpan } | null>(null);
  const [downloadError, setDownloadError] = useState<unknown>(null);
  const [downloading, setDownloading] = useState(false);
  const previousStatus = useRef<ExtractionStatus | null>(null);

  const status = version.data?.extraction_status;
  // When analysis finishes, refresh the data it produces.
  useEffect(() => {
    if (
      status &&
      previousStatus.current &&
      !isExtractionTerminal(previousStatus.current) &&
      isExtractionTerminal(status)
    ) {
      void qc.invalidateQueries({ queryKey: queryKeys.facts });
      void qc.invalidateQueries({ queryKey: queryKeys.resumes });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    }
    previousStatus.current = status ?? null;
  }, [status, qc]);

  const versionFacts = useMemo(
    () => (facts.data ?? []).filter((f) => f.source_resume_version === versionId),
    [facts.data, versionId],
  );

  async function download() {
    if (!version.data) return;
    setDownloading(true);
    setDownloadError(null);
    try {
      saveDownload(await downloadResumeVersion(versionId), version.data.original_filename);
    } catch (error) {
      setDownloadError(error);
    } finally {
      setDownloading(false);
    }
  }

  if (version.isPending) return <Skeleton className="h-96" />;
  if (version.isError) return <ErrorState error={version.error} onRetry={() => version.refetch()} />;
  const v = version.data;
  const tailored = isTailoredVersion(v);
  const busy = isVersionAnalyzing(v);

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <CardTitle>
            Version {v.version_number} · <span className="font-normal">{v.original_filename}</span>
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            {formatBytes(v.size_bytes)} · uploaded {formatDateTime(v.created_at)}
            {v.page_count ? ` · ${v.page_count} page${v.page_count === 1 ? "" : "s"}` : ""}
            {v.scan_status === "scan_skipped" ? " · malware scan skipped" : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {tailored ? <Badge tone="info">Tailored</Badge> : <ExtractionBadge status={v.extraction_status} />}
          <Button variant="outline" size="sm" onClick={download} loading={downloading}>
            Download
          </Button>
          {tailored ? null : (
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              loading={reextract.isPending}
              onClick={() => reextract.mutate(versionId)}
            >
              Analyze again
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="grid gap-4">
        <MutationError error={downloadError} title="Download failed" />
        <MutationError error={reextract.error} title="Could not start the analysis" />
        {tailored ? (
          <p className="text-sm text-muted-foreground">
            A tailored resume saved from a job-specific generation. It is built from your verified profile, so
            it is not analyzed again for profile items.
          </p>
        ) : null}
        {busy ? (
          <Alert tone="info" live="polite" title="Analyzing your resume">
            This usually takes a few seconds. The page updates when it is done.
          </Alert>
        ) : null}
        {!tailored && v.extraction_status === "failed" ? (
          <Alert tone="danger" live="assertive" title="Analysis failed">
            {v.extraction_error_code ? `Reason: ${humanize(v.extraction_error_code)}. ` : ""}
            Try “Analyze again”, or upload a different file (a text-based PDF or DOCX works best).
          </Alert>
        ) : null}
        {!tailored && v.extraction_warnings.length ? (
          <Alert tone="warning" title="Things to check">
            <ul className="list-disc pl-5">
              {v.extraction_warnings.map((w, i) => (
                <li key={i}>{typeof w === "string" ? humanize(w) : "Extraction warning"}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
        {!tailored && v.extraction_status === "completed" ? (
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
            <div className="grid gap-2">
              <h3 className="text-sm font-semibold">Extracted text</h3>
              <TextViewer
                text={v.extracted_text}
                highlight={highlight?.span ?? null}
                label={`Extracted text of ${v.original_filename}`}
              />
            </div>
            <div className="grid content-start gap-2">
              <h3 className="text-sm font-semibold">Items found ({versionFacts.length})</h3>
              <p className="text-xs text-muted-foreground">Select an item to highlight where it came from.</p>
              {facts.isError ? (
                <p className="text-sm text-danger">{errorMessage(facts.error)}</p>
              ) : facts.isPending ? (
                <Skeleton className="h-40" />
              ) : (
                <FactsFromVersion
                  facts={versionFacts}
                  selected={highlight?.id ?? null}
                  onSelect={(fact) => {
                    const span = fact.source_span;
                    if (span) setHighlight((h) => (h?.id === fact.id ? null : { id: fact.id, span }));
                  }}
                />
              )}
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
