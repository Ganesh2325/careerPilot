import Link from "next/link";

import { READINESS_LABELS } from "@/lib/applications";
import { formatDateTime, humanize } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { ExternalLink } from "../common/external-link";
import { Section, TextList } from "./section";

export function SummaryPanel({ application: a }: { application: ApplicationDetail }) {
  return (
    <Section title="Summary">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1">
        {[
          ["Reference", a.reference],
          ["Location", a.location_text || "Not stated"],
          ["Source", humanize(a.source)],
          ["Readiness", READINESS_LABELS[a.readiness]],
          ["Created", formatDateTime(a.created_at)],
          ["Submitted", a.submitted_at ? formatDateTime(a.submitted_at) : "Not submitted"],
        ].map(([term, value]) => (
          <div key={term} className="contents">
            <dt className="text-muted-foreground">{term}</dt>
            <dd className="break-words">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap gap-3">
        {a.job_id ? (
          <Link href={`/jobs/${encodeURIComponent(a.job_id)}`} className="text-primary hover:underline">
            View job in CareerPilot
          </Link>
        ) : null}
        {a.application_url ? (
          <ExternalLink href={a.application_url}>Open the employer&apos;s application page</ExternalLink>
        ) : null}
      </div>
    </Section>
  );
}

export function MatchPanel({ application: a }: { application: ApplicationDetail }) {
  return (
    <Section title="Match">
      {a.match ? (
        <>
          <p className="font-medium">
            {a.match.score} of 100 · {humanize(a.match.category)}
          </p>
          <TextList title="Reasons for" items={a.match.reasons_for} />
          <TextList title="Reasons against" items={a.match.reasons_against} />
          <TextList title="Missing required skills" items={a.match.missing_required_skills} />
        </>
      ) : (
        <p className="text-muted-foreground">This job has not been evaluated.</p>
      )}
    </Section>
  );
}
