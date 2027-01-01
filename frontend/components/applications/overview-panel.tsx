"use client";

import Link from "next/link";
import { useState } from "react";

import { READINESS_LABELS } from "@/lib/applications";
import { downloadResumeVersion, exportGeneration } from "@/lib/api/resumes";
import { saveDownload } from "@/lib/browser";
import { formatDateTime, humanize } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { ExternalLink } from "../common/external-link";
import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Section, TextList } from "./section";

function ResumeFile({ resume }: { resume: NonNullable<ApplicationDetail["resume"]> }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { generation_id: generationId, version_id: versionId } = resume;

  async function open() {
    setPending(true);
    setError(null);
    try {
      // A tailored resume is exported from its generation; otherwise the uploaded file is fetched.
      if (generationId) saveDownload(await exportGeneration(generationId, "pdf"), "resume.pdf");
      else if (versionId) saveDownload(await downloadResumeVersion(versionId), resume.filename ?? "resume");
    } catch (caught) {
      setError(caught);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid justify-items-start gap-2">
      <p className="break-all">{resume.filename ?? "Tailored resume"}</p>
      {generationId || versionId ? (
        <Button variant="outline" size="sm" loading={pending} onClick={open}>
          Open resume file
        </Button>
      ) : null}
      <MutationError error={error} title="Could not open the resume" />
    </div>
  );
}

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

export function ResumePanel({ application: a }: { application: ApplicationDetail }) {
  return (
    <Section title="Resume">
      {a.resume ? (
        <ResumeFile resume={a.resume} />
      ) : (
        <p className="text-muted-foreground">No resume attached yet.</p>
      )}
    </Section>
  );
}
