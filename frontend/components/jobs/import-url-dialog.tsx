"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";

import { useImportJobUrl } from "@/hooks/jobs";
import { isApiError } from "@/lib/api/errors";
import type { ImportUrlResult } from "@/lib/types";
import { httpUrlError } from "@/lib/validation";

import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { Field } from "../ui/field";
import { Input } from "../ui/input";

const IMPORT_ERRORS: Record<string, string> = {
  unsafe_url: "This address cannot be fetched. Use a public https job posting URL.",
  no_job_found: "No job posting was found at this address.",
  source_unavailable: "The site did not respond. Try again later.",
};

export function ImportUrlDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const formId = useId();
  const importJob = useImportJobUrl();
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [result, setResult] = useState<ImportUrlResult | null>(null);

  function close() {
    setUrl("");
    setError(undefined);
    setResult(null);
    importJob.reset();
    onClose();
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = httpUrlError(url, { required: true });
    setError(found);
    if (found) return;
    importJob.mutate(url.trim(), { onSuccess: setResult });
  }

  const apiError = isApiError(importJob.error) ? importJob.error : null;
  const message = apiError
    ? IMPORT_ERRORS[apiError.code]
      ? `${IMPORT_ERRORS[apiError.code]} (${apiError.message})`
      : apiError.message
    : importJob.error?.message;

  return (
    <Dialog
      open={open}
      onClose={close}
      busy={importJob.isPending}
      title="Import a job from a URL"
      description="Paste the address of a public job posting. CareerPilot reads the posting and adds it to your list."
      footer={
        result ? (
          <>
            <Button variant="outline" onClick={close}>
              Close
            </Button>
            <Link
              href={`/jobs/${encodeURIComponent(result.id)}`}
              className={buttonClasses("primary")}
              onClick={close}
            >
              View job
            </Link>
          </>
        ) : (
          <>
            <Button variant="outline" onClick={close} disabled={importJob.isPending}>
              Cancel
            </Button>
            <Button type="submit" form={formId} loading={importJob.isPending}>
              Import
            </Button>
          </>
        )
      }
    >
      {result ? (
        <Alert
          tone={result.duplicate ? "info" : "success"}
          live="polite"
          title={result.duplicate ? "Already in your list" : "Job imported"}
        >
          {result.title} at {result.company_name}
          {result.duplicate
            ? " was already in your list, so nothing new was added."
            : " was added to your list."}
        </Alert>
      ) : (
        <form id={formId} noValidate onSubmit={onSubmit} className="grid gap-3">
          {importJob.error ? (
            <Alert tone="danger" live="assertive" title="Could not import">
              {message}
            </Alert>
          ) : null}
          <Field label="Job posting URL" error={error} required>
            {(c) => (
              <Input
                {...c}
                type="url"
                inputMode="url"
                placeholder="https://"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            )}
          </Field>
        </form>
      )}
    </Dialog>
  );
}
