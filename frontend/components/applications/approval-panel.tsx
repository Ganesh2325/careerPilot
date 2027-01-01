"use client";

import { useApplicationCommand } from "@/hooks/applications";
import { can } from "@/lib/applications";
import { isApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { Section } from "./section";

export function ApprovalPanel({
  application: a,
  unsaved,
}: {
  application: ApplicationDetail;
  unsaved: boolean;
}) {
  const command = useApplicationCommand(a.id);
  const active = a.approvals.find((approval) => approval.status === "active");
  const changed = isApiError(command.error) && command.error.code === "review_changed";
  const answered = a.questions.filter((q) => q.answer.text);

  return (
    <Section title="Approval">
      {active ? (
        <p>
          Approved {formatDateTime(active.approved_at)}, valid until {formatDateTime(active.expires_at)}.
        </p>
      ) : (
        <p className="text-muted-foreground">Not approved.</p>
      )}
      {can(a, "approve") ? (
        <>
          <p className="font-medium">You are approving these saved versions:</p>
          <ul className="list-disc pl-5">
            <li>Resume: {a.resume ? (a.resume.filename ?? "Tailored resume") : "none"}</li>
            <li>Cover letter: {a.cover_letter ? `version ${a.cover_letter.version}` : "none"}</li>
            <li className="break-all">Application page: {a.application_url || "none"}</li>
            <li>
              {answered.length} answer{answered.length === 1 ? "" : "s"}
              <ul className="list-disc pl-5 text-muted-foreground">
                {answered.map((q) => (
                  <li key={q.id} className="break-words">
                    {q.label}: {q.answer.text}
                  </li>
                ))}
              </ul>
            </li>
          </ul>
          <p className="text-muted-foreground">Approving does not submit the application.</p>
          {unsaved ? (
            <p className="text-warning">Save or discard your unsaved changes before approving.</p>
          ) : null}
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
        <MutationError error={command.error} title="That did not work" />
      )}
    </Section>
  );
}
