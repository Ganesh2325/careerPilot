"use client";

import Link from "next/link";

import { useApplicationCommand } from "@/hooks/applications";
import { duplicateView } from "@/lib/application-integrity";
import { APPLICATION_STATUS_LABELS, can } from "@/lib/applications";
import { humanize } from "@/lib/format";
import { APPLICATION_STATUSES, type ApplicationDetail } from "@/lib/types";

import { Alert } from "../ui/alert";
import { Button } from "../ui/button";
import { CommandError } from "./command-error";

function statusLabel(status: string): string {
  const known = APPLICATION_STATUSES.find((s) => s === status);
  return known ? APPLICATION_STATUS_LABELS[known] : humanize(status);
}

export function DuplicatePanel({ application: a }: { application: ApplicationDetail }) {
  const command = useApplicationCommand(a.id);
  const view = duplicateView(a);
  if (!view) return null;
  return (
    <section aria-label="Duplicate check" className="grid gap-2 text-sm">
      <Alert tone={view.tone} title={view.title}>
        {view.message ? <p className="break-words">{view.message}</p> : null}
        {view.matches.length ? (
          <ul aria-label="Matching applications" className="mt-1 grid gap-2">
            {view.matches.map((match) => (
              <li key={match.application_id} className="break-words">
                <Link
                  href={`/applications/${encodeURIComponent(match.application_id)}`}
                  className="font-medium text-primary hover:underline"
                >
                  {match.job_title}
                </Link>
                <p>
                  {[match.company_name, match.location_text, statusLabel(match.status)]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {match.reason ? <p className="text-muted-foreground">{match.reason}</p> : null}
              </li>
            ))}
          </ul>
        ) : null}
      </Alert>
      {can(a, "confirm_separate") ? (
        <Button
          variant="outline"
          size="sm"
          className="justify-self-start"
          loading={command.isPending}
          onClick={() => command.mutate({ type: "confirmSeparate" })}
        >
          This is a different vacancy
        </Button>
      ) : null}
      <CommandError error={command.error} title="Could not record your decision" />
    </section>
  );
}
