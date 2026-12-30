"use client";

import { useEffect, useState } from "react";

import Link from "next/link";

import { useResume, useResumes, useResumeVersion, useUpdateResume } from "@/hooks/resumes";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { isTailoredVersion, studioHref } from "@/lib/generation";
import type { Resume } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Badge } from "../ui/badge";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Skeleton, SkeletonList } from "../ui/skeleton";
import { DeleteResumeDialog } from "./delete-resume-dialog";
import { ExtractionBadge } from "./extraction-badge";
import { UploadDropzone } from "./upload-dropzone";
import { VersionPanel } from "./version-panel";

function ResumeList({
  resumes,
  selected,
  onSelect,
}: {
  resumes: Resume[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <ul className="grid gap-2" aria-label="Your resumes">
      {resumes.map((resume) => (
        <li key={resume.id}>
          <button
            type="button"
            aria-current={selected === resume.id ? "true" : undefined}
            onClick={() => onSelect(resume.id)}
            className={cn(
              "grid w-full gap-1.5 rounded-lg border px-3 py-2.5 text-left motion-safe:transition-colors focus-visible:outline-2 focus-visible:outline-ring",
              selected === resume.id ? "border-primary bg-accent" : "border-border bg-card hover:bg-muted",
            )}
          >
            <span className="flex items-center justify-between gap-2">
              <span className="truncate text-sm font-medium">{resume.title}</span>
              {resume.is_master ? (
                <Badge tone="primary">
                  <Icon name="star" className="h-3 w-3" /> Master
                </Badge>
              ) : isTailoredVersion(resume.latest_version) ? (
                <Badge tone="info">Tailored</Badge>
              ) : null}
            </span>
            <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
              <span>Updated {formatDate(resume.updated_at)}</span>
              {resume.latest_version && !isTailoredVersion(resume.latest_version) ? (
                <ExtractionBadge status={resume.latest_version.extraction_status} />
              ) : null}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function ResumeDetailPanel({
  resumeId,
  initialVersionId,
  onDeleted,
}: {
  resumeId: string;
  initialVersionId: string | null;
  onDeleted: () => void;
}) {
  const detail = useResume(resumeId);
  const update = useUpdateResume();
  const [versionId, setVersionId] = useState<string | null>(initialVersionId);
  const [deleting, setDeleting] = useState(false);

  const versions = detail.data?.versions ?? [];
  useEffect(() => {
    const first = detail.data?.versions[0];
    if (first && (!versionId || !detail.data?.versions.some((v) => v.id === versionId)))
      setVersionId(first.id);
  }, [detail.data, versionId]);

  if (detail.isPending) return <Skeleton className="h-96" />;
  if (detail.isError) return <ErrorState error={detail.error} onRetry={() => detail.refetch()} />;
  const resume = detail.data;
  // Tailored versions are generated for one job; they are never analyzed and cannot become the master.
  const tailored = versions.some(isTailoredVersion);

  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <CardTitle className="flex items-center gap-2">
              {resume.title}
              {resume.is_master ? <Badge tone="primary">Master resume</Badge> : null}
              {tailored ? <Badge tone="info">Tailored</Badge> : null}
            </CardTitle>
            <CardDescription>
              {versions.length} version{versions.length === 1 ? "" : "s"} · created{" "}
              {formatDate(resume.created_at)}
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            {!resume.is_master && !tailored ? (
              <Button
                variant="outline"
                size="sm"
                loading={update.isPending}
                onClick={() => update.mutate({ id: resume.id, body: { is_master: true } })}
              >
                Set as master
              </Button>
            ) : null}
            <Button variant="outline" size="sm" onClick={() => setDeleting(true)}>
              <Icon name="trash" /> Delete
            </Button>
          </div>
        </CardHeader>
        <CardContent className="grid gap-4">
          <MutationError error={update.error} title="Could not update the resume" />
          <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="grid content-start gap-2">
              <h3 className="text-sm font-semibold">Version history</h3>
              <ol className="grid gap-1.5">
                {versions.map((v) => (
                  <li key={v.id}>
                    <button
                      type="button"
                      aria-pressed={versionId === v.id}
                      onClick={() => setVersionId(v.id)}
                      className={cn(
                        "flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-sm focus-visible:outline-2 focus-visible:outline-ring",
                        versionId === v.id ? "border-primary bg-accent" : "border-border hover:bg-muted",
                      )}
                    >
                      <span className="min-w-0">
                        <span className="font-medium">v{v.version_number}</span>{" "}
                        <span className="truncate text-muted-foreground">{v.original_filename}</span>
                        <span className="block text-xs text-muted-foreground">
                          {formatDate(v.created_at)}
                        </span>
                      </span>
                      {isTailoredVersion(v) ? (
                        <Badge tone="info">Tailored</Badge>
                      ) : (
                        <ExtractionBadge status={v.extraction_status} />
                      )}
                    </button>
                  </li>
                ))}
              </ol>
            </div>
            {tailored ? (
              <div className="grid content-start gap-2 text-sm">
                <h3 className="font-semibold">Tailored for a job</h3>
                <p className="text-muted-foreground">
                  These versions were saved from tailored resumes. Open the Tailored tab to compare, export,
                  or regenerate them.
                </p>
                <Link href={studioHref("tailored")} className={buttonClasses("outline", "sm", "w-fit")}>
                  Open tailored resumes
                </Link>
              </div>
            ) : (
              <div className="grid content-start gap-2">
                <h3 className="text-sm font-semibold">Upload a new version</h3>
                <UploadDropzone
                  compact
                  resumeId={resume.id}
                  onUploaded={(result) => setVersionId(result.id)}
                />
              </div>
            )}
          </div>
        </CardContent>
      </Card>
      {versionId ? <VersionPanel key={versionId} versionId={versionId} /> : null}
      <DeleteResumeDialog
        resume={resume}
        open={deleting}
        onClose={() => setDeleting(false)}
        onDeleted={onDeleted}
      />
    </div>
  );
}

/**
 * Uploads tab. `focusVersionId` (from `?version=`) opens the resume that owns that version, for
 * example right after a tailored resume was saved as a version.
 */
export function UploadsTab({ focusVersionId }: { focusVersionId: string | null }) {
  const resumes = useResumes();
  const focus = useResumeVersion(focusVersionId);
  const focusResumeId = focus.data?.resume ?? null;
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    if (focusResumeId) setSelected(focusResumeId);
  }, [focusResumeId]);

  useEffect(() => {
    const list = resumes.data;
    if (!list?.length) return;
    if (focusVersionId && focus.isPending) return;
    if (!selected || !list.some((r) => r.id === selected)) {
      setSelected((list.find((r) => r.is_master) ?? list[0])?.id ?? null);
    }
  }, [resumes.data, selected, focusVersionId, focus.isPending]);

  return (
    <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <div className="grid content-start gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Upload a resume</CardTitle>
          </CardHeader>
          <CardContent>
            <UploadDropzone onUploaded={(result) => setSelected(result.resume)} />
          </CardContent>
        </Card>
        {resumes.isPending ? (
          <SkeletonList rows={3} label="Loading resumes" />
        ) : resumes.isError ? (
          <ErrorState error={resumes.error} onRetry={() => resumes.refetch()} />
        ) : resumes.data.length ? (
          <ResumeList resumes={resumes.data} selected={selected} onSelect={setSelected} />
        ) : null}
      </div>
      <div>
        {resumes.isSuccess && resumes.data.length === 0 ? (
          <EmptyState
            icon={<Icon name="resume" />}
            title="No resumes yet"
            description="Upload your latest resume to build your career profile. CareerPilot links every extracted item to the lines it came from."
          />
        ) : selected ? (
          <ResumeDetailPanel
            key={selected}
            resumeId={selected}
            initialVersionId={selected === focusResumeId ? focusVersionId : null}
            onDeleted={() => setSelected(null)}
          />
        ) : resumes.isPending ? (
          <Skeleton className="h-96" />
        ) : null}
      </div>
    </div>
  );
}
