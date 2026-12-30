"use client";

import Link from "next/link";
import { useId, useRef, useState, type DragEvent } from "react";

import { useUploadResume } from "@/hooks/resumes";
import { isApiError } from "@/lib/api/errors";
import { cn } from "@/lib/cn";
import type { UploadResult } from "@/lib/types";
import { precheckResumeFile, RESUME_ACCEPT, uploadErrorMessage } from "@/lib/upload";

import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Icon } from "../ui/icons";

export function UploadDropzone({
  resumeId,
  onUploaded,
  compact = false,
}: {
  /** Add a new version to this resume instead of creating a new resume. */
  resumeId?: string;
  onUploaded?: (result: UploadResult) => void;
  compact?: boolean;
}) {
  const inputId = useId();
  const helpId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<UploadResult | null>(null);
  const upload = useUploadResume();

  function start(file: File | undefined) {
    if (!file) return;
    setLastResult(null);
    upload.reset();
    const problem = precheckResumeFile(file);
    setLocalError(problem);
    if (problem) return;
    upload.mutate(
      { file, resumeId },
      {
        onSuccess: (result) => {
          setLastResult(result);
          onUploaded?.(result);
        },
      },
    );
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    start(event.dataTransfer.files[0]);
  }

  const serverError = upload.error;
  const errorCode = isApiError(serverError) ? serverError.code : null;

  return (
    <div className="grid gap-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 text-center motion-safe:transition-colors",
          compact ? "py-5" : "py-10",
          dragging ? "border-primary bg-accent" : "border-border bg-subtle",
        )}
      >
        <div
          className="flex h-10 w-10 items-center justify-center rounded-full bg-accent text-accent-foreground"
          aria-hidden="true"
        >
          <Icon name="upload" className="h-5 w-5" />
        </div>
        <div className="grid gap-1">
          <p className="text-sm font-medium">
            {resumeId ? "Drop a new version here" : "Drag and drop your resume here"}
          </p>
          <p id={helpId} className="text-xs text-muted-foreground">
            PDF, DOCX, or TXT, up to 5 MB. Files are scanned before they are stored.
          </p>
        </div>
        <input
          ref={input}
          id={inputId}
          type="file"
          accept={RESUME_ACCEPT}
          className="sr-only"
          aria-describedby={helpId}
          onChange={(event) => {
            start(event.target.files?.[0]);
            event.target.value = "";
          }}
        />
        <Button variant="outline" size="sm" loading={upload.isPending} onClick={() => input.current?.click()}>
          {upload.isPending ? "Uploading…" : "Choose a file"}
        </Button>
        <label htmlFor={inputId} className="sr-only">
          {resumeId ? "Upload a new resume version" : "Upload a resume"}
        </label>
      </div>
      {localError ? (
        <Alert tone="danger" live="assertive" title="This file cannot be uploaded">
          {localError}
        </Alert>
      ) : null}
      {serverError ? (
        <Alert tone="danger" live="assertive" title="Upload failed">
          <p>{uploadErrorMessage(errorCode ?? "", serverError.message)}</p>
          {errorCode === "consent_required" ? (
            <Link
              href="/settings/privacy"
              className="mt-1 inline-block font-medium text-primary hover:underline"
            >
              Open privacy settings
            </Link>
          ) : null}
        </Alert>
      ) : null}
      {lastResult ? (
        <Alert
          tone={lastResult.duplicate ? "info" : "success"}
          live="polite"
          title={lastResult.duplicate ? "Already uploaded" : "Resume uploaded"}
        >
          {lastResult.duplicate
            ? `You uploaded this exact file before (${lastResult.original_filename}). The existing version is used.`
            : `${lastResult.original_filename} was stored as version ${lastResult.version_number}. Analysis has started.`}
        </Alert>
      ) : null}
    </div>
  );
}
