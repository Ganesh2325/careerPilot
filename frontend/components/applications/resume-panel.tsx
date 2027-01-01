"use client";

import Link from "next/link";
import { useState } from "react";

import { useGeneration, useResumeVersion } from "@/hooks/resumes";
import { downloadResumeVersion, exportGeneration } from "@/lib/api/resumes";
import { checksFor, latestDocument } from "@/lib/application-review";
import { saveDownload } from "@/lib/browser";
import { formatDateTime, isExtractionTerminal } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { ChangeList } from "../resumes/change-list";
import { Comparison } from "../resumes/comparison";
import { DecisionBadge } from "../resumes/generation-badges";
import { ResumePaper } from "../resumes/resume-paper";
import { TextViewer } from "../resumes/text-viewer";
import { Button } from "../ui/button";
import { SkeletonList } from "../ui/skeleton";
import { CheckList } from "./check-list";
import { Section } from "./section";

/** The file is fetched with the bearer token; no storage URL is ever linked or framed. */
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

function GeneratedResume({ id }: { id: string }) {
  const query = useGeneration(id);
  const [comparing, setComparing] = useState(false);
  if (query.isPending) return <SkeletonList rows={3} label="Loading resume preview" />;
  if (!query.data) {
    return (
      <ErrorState
        error={query.error}
        title="Could not load the resume preview"
        onRetry={() => query.refetch()}
        retrying={query.isFetching}
      />
    );
  }
  const generation = query.data;
  const comparable = Boolean(generation.original_document && generation.changes.length);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
        <DecisionBadge decision={generation.decision} />
        <span>
          Profile version {generation.profile_version} · created {formatDateTime(generation.created_at)}
        </span>
      </div>
      <Link href={`/resumes/tailor/${encodeURIComponent(id)}`} className="text-primary hover:underline">
        Open in Resume Studio
      </Link>
      {comparing ? null : generation.document ? (
        <div className="mx-auto w-full max-w-2xl">
          <ResumePaper
            document={generation.document}
            layout={generation.layout}
            label="Resume in this application"
          />
        </div>
      ) : (
        <p className="text-muted-foreground">The resume has no preview yet.</p>
      )}
      {comparable ? (
        <>
          <Button
            variant="outline"
            size="sm"
            className="justify-self-start"
            aria-expanded={comparing}
            onClick={() => setComparing((v) => !v)}
          >
            {comparing ? "Hide comparison" : "Compare with the original resume"}
          </Button>
          {comparing ? (
            <div className="grid min-w-0 gap-4">
              <Comparison generation={generation} />
              <ChangeList generation={generation} readOnly />
            </div>
          ) : null}
        </>
      ) : null}
    </>
  );
}

function UploadedResume({ id }: { id: string }) {
  const query = useResumeVersion(id);
  if (query.isPending) return <SkeletonList rows={3} label="Loading resume text" />;
  if (!query.data) {
    return (
      <ErrorState
        error={query.error}
        title="Could not load the resume text"
        onRetry={() => query.refetch()}
        retrying={query.isFetching}
      />
    );
  }
  const version = query.data;
  return (
    <>
      <p className="text-muted-foreground">
        Your uploaded file, version {version.version_number} · uploaded {formatDateTime(version.created_at)}
      </p>
      {isExtractionTerminal(version.extraction_status) ? (
        <TextViewer
          text={version.extracted_text}
          highlight={null}
          label={`Extracted text of ${version.original_filename}`}
        />
      ) : (
        <p role="status">The text of this file is still being read.</p>
      )}
    </>
  );
}

export function ResumePanel({ application: a }: { application: ApplicationDetail }) {
  const { resume } = a;
  const record = latestDocument(a.documents, "resume");
  return (
    <Section title="Resume">
      <CheckList checks={checksFor(a, "resume")} label="Resume checks" />
      {resume ? (
        <>
          {record ? (
            <p className="text-muted-foreground">
              Application resume version {record.version} · recorded {formatDateTime(record.created_at)}
            </p>
          ) : null}
          <ResumeFile resume={resume} />
          {resume.generation_id ? (
            <GeneratedResume key={resume.generation_id} id={resume.generation_id} />
          ) : resume.version_id ? (
            <UploadedResume key={resume.version_id} id={resume.version_id} />
          ) : null}
        </>
      ) : (
        <p className="text-muted-foreground">No resume attached yet.</p>
      )}
    </Section>
  );
}
