import Link from "next/link";

import { READINESS_LABELS } from "@/lib/applications";
import { formatDate } from "@/lib/format";
import type { ApplicationSummary } from "@/lib/types";

import { Badge } from "../ui/badge";
import { StatusBadge } from "./status-badge";

export function ApplicationCard({ application: a }: { application: ApplicationSummary }) {
  return (
    <article className="grid gap-2 rounded-lg border border-border bg-card p-3 text-sm shadow-xs">
      <div className="grid gap-0.5">
        <h3 className="font-semibold break-words">
          <Link
            href={`/applications/${encodeURIComponent(a.id)}`}
            className="hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {a.job_title}
          </Link>
        </h3>
        <p className="break-words">{a.company_name}</p>
        <p className="text-xs text-muted-foreground">
          {[a.location_text, a.reference].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        <StatusBadge status={a.status} />
        {a.match_score === null ? null : <Badge tone="info">Match {a.match_score}</Badge>}
        {a.readiness === "needs_input" || a.readiness === "blocked" ? (
          <Badge tone="warning">{READINESS_LABELS[a.readiness]}</Badge>
        ) : null}
        {a.duplicate_warning ? <Badge tone="warning">Possible duplicate</Badge> : null}
      </div>
      <p className="text-xs text-muted-foreground">
        {a.submitted_at ? `Submitted ${formatDate(a.submitted_at)}` : `Created ${formatDate(a.created_at)}`}
        {a.next_followup_at ? ` · Follow up ${formatDate(a.next_followup_at)}` : ""}
      </p>
    </article>
  );
}
