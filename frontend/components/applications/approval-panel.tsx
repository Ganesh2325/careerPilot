"use client";

import { useEffect, useState } from "react";

import { useApplicationCommand } from "@/hooks/applications";
import { endedApprovalTitle } from "@/lib/application-integrity";
import { approvalSummary, approvalView } from "@/lib/application-review";
import { can } from "@/lib/applications";
import { isApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { CommandError } from "./command-error";
import { Section } from "./section";

/** Current time, refreshed so that "time remaining" stays true while the page is open. */
function useNow(intervalMs = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function Summary({ application }: { application: ApplicationDetail }) {
  const summary = approvalSummary(application);
  return (
    <section aria-label="What you are approving" className="grid gap-2 rounded-lg border border-border p-3">
      <h3 className="font-medium">You are approving these saved versions:</h3>
      <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[9rem_minmax(0,1fr)]">
        <dt className="text-muted-foreground">Resume</dt>
        <dd className="break-all">{summary.resume}</dd>
        <dt className="text-muted-foreground">Cover letter</dt>
        <dd>{summary.coverLetter}</dd>
        <dt className="text-muted-foreground">Application page</dt>
        <dd className="break-all">{summary.applicationUrl}</dd>
      </dl>
      <h4 className="font-medium">Answers ({summary.answers.length})</h4>
      <ul aria-label="Answers you are approving" className="grid gap-1">
        {summary.answers.map((answer) => (
          <li key={answer.id} className="whitespace-pre-wrap break-words">
            <span className="font-medium">{answer.label}:</span>{" "}
            <span className={answer.answered ? undefined : "text-muted-foreground"}>{answer.text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ApprovalPanel({
  application: a,
  unsaved,
}: {
  application: ApplicationDetail;
  unsaved: boolean;
}) {
  const command = useApplicationCommand(a.id);
  const view = approvalView(a, useNow());
  const changed = isApiError(command.error) && command.error.code === "review_changed";

  return (
    <Section title="Approval">
      <p className="flex flex-wrap items-center gap-2">
        <span>Approval status:</span>
        <Badge tone={view.tone}>{view.label}</Badge>
      </p>
      {view.status === "active" && view.approvedAt ? (
        <p>
          Approved {formatDateTime(view.approvedAt)}
          {view.expiresAt ? `, valid until ${formatDateTime(view.expiresAt)}` : ""}.
          {view.remaining ? ` Time remaining: ${view.remaining}.` : ""}
        </p>
      ) : null}
      {view.status === "expired" && view.expiresAt ? (
        <p>The approval expired {formatDateTime(view.expiresAt)}. Review and approve again.</p>
      ) : null}
      {view.changed ? (
        <Alert tone="warning" title={endedApprovalTitle(view.reason)}>
          {view.reason || "Review the current versions and approve again."}
        </Alert>
      ) : view.reason && view.status !== "active" && view.status !== "none" ? (
        <p className="text-muted-foreground">{view.reason}</p>
      ) : null}
      {can(a, "revoke_approval") ? (
        <Button
          variant="outline"
          className="justify-self-start"
          loading={command.isPending && command.variables?.type === "revoke"}
          onClick={() => command.mutate({ type: "revoke" })}
        >
          Revoke approval
        </Button>
      ) : null}
      {changed ? (
        <Alert tone="warning" title="The application changed" live="assertive">
          Nothing was approved. The latest version has been loaded. Review it, then approve again.
        </Alert>
      ) : (
        <CommandError error={command.error} title="That did not work" />
      )}
      {can(a, "approve") ? (
        <>
          <p className="text-muted-foreground">Approving does not submit the application.</p>
          {unsaved ? (
            <p className="text-warning">Save or discard your unsaved changes before approving.</p>
          ) : null}
          <Summary application={a} />
          <Button
            className="justify-self-start"
            disabled={unsaved}
            loading={command.isPending && command.variables?.type === "approve"}
            onClick={() => command.mutate({ type: "approve", checksum: a.review_checksum })}
          >
            Approve
          </Button>
        </>
      ) : null}
    </Section>
  );
}
