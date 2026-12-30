"use client";

import { errorMessage, isApiError } from "@/lib/api/errors";

import { Alert } from "../ui/alert";
import { Button } from "../ui/button";

/** Error with the API's message and a retry button. */
export function ErrorState({
  error,
  onRetry,
  title = "Could not load this section",
  retrying = false,
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
  retrying?: boolean;
}) {
  const code = isApiError(error) ? error.code : null;
  return (
    <Alert
      tone="danger"
      title={title}
      live="assertive"
      action={
        onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry} loading={retrying}>
            Try again
          </Button>
        ) : null
      }
    >
      <p>{errorMessage(error)}</p>
      {code && code !== "network_error" ? (
        <p className="mt-1 text-xs text-muted-foreground">Error code: {code}</p>
      ) : null}
    </Alert>
  );
}

/** Inline error for a failed mutation, or nothing. */
export function MutationError({ error, title }: { error: unknown; title?: string }) {
  if (!error) return null;
  return (
    <Alert tone="danger" title={title} live="assertive">
      {errorMessage(error)}
    </Alert>
  );
}
