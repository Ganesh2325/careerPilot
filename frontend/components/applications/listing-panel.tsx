"use client";

import { useApplicationCommand } from "@/hooks/applications";
import { listingView } from "@/lib/application-review";
import { can } from "@/lib/applications";
import { formatDateTime } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { ExternalLink } from "../common/external-link";
import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button } from "../ui/button";

export function ListingPanel({ application: a }: { application: ApplicationDetail }) {
  const command = useApplicationCommand(a.id);
  const view = listingView(a.listing);
  if (!view) return null;
  const relink = can(a, "relink");
  return (
    <section aria-label="Job listing status" className="grid gap-2 text-sm">
      <Alert tone={view.tone} title={view.title}>
        {view.message ? <p>{view.message}</p> : null}
        {a.listing?.last_verified_at ? (
          <p className="text-muted-foreground">Last checked {formatDateTime(a.listing.last_verified_at)}</p>
        ) : null}
        {a.listing?.posted_at ? (
          <p className="text-muted-foreground">Posted {formatDateTime(a.listing.posted_at)}</p>
        ) : null}
      </Alert>
      {relink ? (
        <div className="grid gap-2 rounded-lg border border-border bg-card p-3">
          <h2 className="font-semibold">Possible replacement listings</h2>
          {view.candidates.length ? (
            <>
              <p className="text-muted-foreground">
                Check a listing before using it. Changing the listing cancels any approval.
              </p>
              <ul className="grid gap-2">
                {view.candidates.map((candidate) => (
                  <li
                    key={candidate.job_id}
                    className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2"
                  >
                    <div className="min-w-0">
                      <p className="font-medium break-words">{candidate.title}</p>
                      <p className="text-muted-foreground break-words">
                        {[candidate.company_name, candidate.location_text].filter(Boolean).join(" · ")}
                      </p>
                      {candidate.apply_url ? (
                        <ExternalLink href={candidate.apply_url}>View this listing</ExternalLink>
                      ) : null}
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={command.isPending}
                      loading={
                        command.isPending &&
                        command.variables?.type === "relink" &&
                        command.variables.jobId === candidate.job_id
                      }
                      onClick={() => command.mutate({ type: "relink", jobId: candidate.job_id })}
                    >
                      Use this listing<span className="sr-only">: {candidate.title}</span>
                    </Button>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-muted-foreground">No verified replacement was found.</p>
          )}
          <MutationError error={command.error} title="Could not change the listing" />
        </div>
      ) : null}
    </section>
  );
}
