import { APPLICATION_STATUS_LABELS } from "@/lib/applications";
import { formatDateTime, humanize } from "@/lib/format";
import { APPLICATION_STATUSES, type ApplicationDetail } from "@/lib/types";

import { Section } from "./section";

function label(status: string): string {
  const known = APPLICATION_STATUSES.find((s) => s === status);
  return known ? APPLICATION_STATUS_LABELS[known] : humanize(status);
}

export function HistoryPanel({ application: a }: { application: ApplicationDetail }) {
  return (
    <>
      <Section title="History">
        {a.history.length === 0 ? <p className="text-muted-foreground">No changes yet.</p> : null}
        <ol className="grid gap-3">
          {a.history.map((h, index) => (
            <li key={`${h.created_at}-${index}`}>
              <p className="font-medium">
                {h.previous_status ? `${label(h.previous_status)} to ` : ""}
                {label(h.new_status)}
              </p>
              <p className="text-muted-foreground">
                {formatDateTime(h.created_at)} · {humanize(h.change_source)}
                {h.reason ? ` · ${h.reason}` : ""}
              </p>
            </li>
          ))}
        </ol>
      </Section>
      <Section title="Approvals history">
        {a.approvals.length === 0 ? <p className="text-muted-foreground">No approvals yet.</p> : null}
        <ul className="grid gap-2">
          {a.approvals.map((approval) => (
            <li key={approval.id}>
              <p className="font-medium">{humanize(approval.status)}</p>
              <p className="text-muted-foreground break-words">
                Approved {formatDateTime(approval.approved_at)}
                {approval.revoked_at ? ` · revoked ${formatDateTime(approval.revoked_at)}` : ""}
                {approval.document_versions.length ? ` · ${approval.document_versions.join(", ")}` : ""}
              </p>
            </li>
          ))}
        </ul>
      </Section>
      <Section title="Submission attempts">
        {a.submission_attempts.length === 0 ? <p className="text-muted-foreground">None.</p> : null}
        <ul className="grid gap-2">
          {a.submission_attempts.map((attempt) => (
            <li key={attempt.id}>
              <p className="font-medium">
                #{attempt.attempt_number} · {humanize(attempt.status)}
              </p>
              <p className="text-muted-foreground break-words">
                {formatDateTime(attempt.attempted_at)} · {humanize(attempt.channel)}
                {attempt.confirmation_reference ? ` · Reference ${attempt.confirmation_reference}` : ""}
                {attempt.failure_message ? ` · ${attempt.failure_message}` : ""}
              </p>
              {attempt.retrospective ? (
                <p className="text-muted-foreground">
                  Reported after the fact: you recorded a submission you had made earlier.
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}
