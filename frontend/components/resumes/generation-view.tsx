"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useAcceptGeneration, useDeleteGeneration, useGeneration, useTailorResume } from "@/hooks/resumes";
import { exportGeneration } from "@/lib/api/resumes";
import { isApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  acceptBlockReason,
  canExport,
  generationProgressSteps,
  isGenerationTerminal,
  PAGE_SIZE_LABELS,
  pageCountLabel,
  regenerateInput,
  studioHref,
} from "@/lib/generation";
import type { ResumeGeneration } from "@/lib/types";

import { StageStepper } from "../agents/stage-stepper";
import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button, buttonClasses } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Dialog } from "../ui/dialog";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";
import { ChangeList } from "./change-list";
import { Comparison } from "./comparison";
import { ExportButtons } from "./export-buttons";
import {
  DecisionBadge,
  GenerationProviderBadge,
  GenerationStatusBadge,
  QualityBadge,
} from "./generation-badges";
import { KeywordCoveragePanel } from "./keyword-coverage-panel";
import { QualityBlockAlert, QualityGatesPanel } from "./quality-gates-panel";
import { TailorError, TailorOptionsForm, type TailorChoice } from "./tailor-options";

function acceptErrorMessage(error: unknown): string | null {
  if (!isApiError(error)) return null;
  if (error.code === "quality_blocked")
    return "Quality checks block saving this resume. Fix the blocking issues first.";
  if (error.code === "not_completed")
    return "The resume is not ready yet. Wait until it finishes, then try again.";
  return null;
}

function Header({ generation }: { generation: ResumeGeneration }) {
  const job = generation.job;
  return (
    <div className="grid gap-3">
      <Link
        href={studioHref("tailored")}
        className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <Icon name="chevronLeft" /> Tailored resumes
      </Link>
      <div className="grid gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">
          {job ? `Resume for ${job.title}` : "Tailored resume"}
        </h1>
        <p className="text-sm text-muted-foreground">
          {job ? (
            <>
              <Link
                href={`/jobs/${encodeURIComponent(job.id)}`}
                className="font-medium text-foreground hover:underline"
              >
                {job.company_name} · {job.title}
              </Link>{" "}
              ·{" "}
            </>
          ) : (
            "The job is no longer available · "
          )}
          Created {formatDateTime(generation.created_at)} · profile version {generation.profile_version}
          {generation.workflow_id ? (
            <>
              {" · "}
              <Link
                href={`/agents/workflows/${encodeURIComponent(generation.workflow_id)}`}
                className="text-primary hover:underline"
              >
                Prepared by a workflow
              </Link>
            </>
          ) : null}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {generation.status !== "completed" ? <GenerationStatusBadge status={generation.status} /> : null}
        <DecisionBadge decision={generation.decision} />
        {isGenerationTerminal(generation.status) ? (
          <QualityBadge passed={generation.quality ? generation.quality.passed : null} />
        ) : null}
        {generation.layout ? (
          <Badge tone={generation.layout.fits ? "success" : "warning"}>
            {pageCountLabel(generation.layout.page_count, generation.layout.page_limit)}
          </Badge>
        ) : (
          <Badge>Limit {pageCountLabel(generation.options.page_limit)}</Badge>
        )}
        <Badge>{PAGE_SIZE_LABELS[generation.options.page_size] ?? generation.options.page_size}</Badge>
        <GenerationProviderBadge generation={generation} />
        {generation.accepted_at ? (
          <Badge tone="success">
            <Icon name="check" className="h-3 w-3" /> Saved as version
          </Badge>
        ) : null}
      </div>
    </div>
  );
}

function InProgress({ generation }: { generation: ResumeGeneration }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Preparing your tailored resume</CardTitle>
        <CardDescription>This page updates on its own every few seconds.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <Progress value={null} label="Tailoring progress" />
        <StageStepper stages={generationProgressSteps(generation.status)} laterPhase={5} />
      </CardContent>
    </Card>
  );
}

function DeleteDialog({
  open,
  onClose,
  generation,
}: {
  open: boolean;
  onClose: () => void;
  generation: ResumeGeneration;
}) {
  const remove = useDeleteGeneration();
  const router = useRouter();
  function close() {
    remove.reset();
    onClose();
  }
  return (
    <Dialog
      open={open}
      onClose={close}
      busy={remove.isPending}
      title="Delete this tailored resume?"
      description="The comparison, change list and checks for this generation are removed."
      footer={
        <>
          <Button variant="outline" onClick={close} disabled={remove.isPending}>
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(generation.id, { onSuccess: () => router.push(studioHref("tailored")) })
            }
          >
            Delete
          </Button>
        </>
      }
    >
      <div className="grid gap-3 text-sm">
        <MutationError error={remove.error} title="Could not delete" />
        {generation.saved_version_id ? (
          <p className="text-muted-foreground">
            The resume version you already saved from it stays in Uploads.
          </p>
        ) : null}
      </div>
    </Dialog>
  );
}

function Actions({ generation }: { generation: ResumeGeneration }) {
  const router = useRouter();
  const accept = useAcceptGeneration();
  const tailor = useTailorResume();
  const [deleting, setDeleting] = useState(false);
  const [regenMode, setRegenMode] = useState<"same" | "custom">("same");
  const blockReason = acceptBlockReason(generation);
  const exportable = canExport(generation);
  const terminal = isGenerationTerminal(generation.status);

  function regenerate(choice: TailorChoice, mode: "same" | "custom") {
    const input = regenerateInput(generation, choice);
    if (!input) return;
    setRegenMode(mode);
    tailor.mutate(input, {
      onSuccess: (next) => {
        if (next.id !== generation.id) router.push(`/resumes/tailor/${encodeURIComponent(next.id)}`);
      },
    });
  }

  const acceptMessage = acceptErrorMessage(accept.error);
  const savedVersion = generation.saved_version_id;
  const jobLabel = generation.job
    ? `${generation.job.company_name} ${generation.job.title}`
    : "tailored resume";

  return (
    <Card>
      <CardHeader>
        <CardTitle>Actions</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-2">
          <h3 className="text-sm font-semibold">Export</h3>
          <ExportButtons
            fetchFile={(format) => exportGeneration(generation.id, format)}
            fileLabel={jobLabel}
            disabled={!exportable}
            disabledReason={exportable ? undefined : "Export is available when the resume is ready."}
          />
        </div>

        <div className="grid gap-2">
          <h3 className="text-sm font-semibold">Save</h3>
          {savedVersion ? (
            <Alert
              tone="success"
              live="polite"
              title="Saved as a resume version"
              action={
                <Link
                  href={studioHref("uploads", { version: savedVersion })}
                  className={buttonClasses("outline", "sm")}
                >
                  Open in Uploads
                </Link>
              }
            >
              {generation.accepted_at ? `Saved ${formatDateTime(generation.accepted_at)}.` : null}
            </Alert>
          ) : (
            <div className="grid gap-1.5">
              <Button
                className="w-fit"
                disabled={blockReason !== null}
                loading={accept.isPending}
                aria-describedby={blockReason ? "accept-reason" : undefined}
                onClick={() => accept.mutate(generation.id)}
              >
                <Icon name="check" /> Accept and save as version
              </Button>
              {blockReason ? (
                <p id="accept-reason" className="text-xs text-muted-foreground">
                  {blockReason}
                </p>
              ) : (
                <p className="text-xs text-muted-foreground">
                  Adds this resume to Uploads as a tailored version you can download any time.
                </p>
              )}
            </div>
          )}
          {acceptMessage ? (
            <Alert tone="danger" title="Could not save" live="assertive">
              {acceptMessage}
            </Alert>
          ) : (
            <MutationError error={accept.error} title="Could not save" />
          )}
        </div>

        <div className="grid gap-2">
          <h3 className="text-sm font-semibold">Regenerate</h3>
          {generation.job ? (
            <>
              <div>
                <Button
                  variant="outline"
                  size="sm"
                  loading={tailor.isPending && regenMode === "same"}
                  disabled={!terminal || tailor.isPending}
                  onClick={() => regenerate({}, "same")}
                >
                  <Icon name="refresh" /> Regenerate with the same options
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">Or choose different options:</p>
              <TailorOptionsForm
                initialPageLimit={generation.options.page_limit}
                initialPageSize={generation.options.page_size}
                submitLabel="Regenerate"
                pending={tailor.isPending && regenMode === "custom"}
                disabled={!terminal || (tailor.isPending && regenMode === "same")}
                onSubmit={(choice) => regenerate(choice, "custom")}
              />
              <TailorError error={tailor.error} />
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              The job was removed, so this resume cannot be regenerated.
            </p>
          )}
        </div>

        <div className="border-t border-border pt-4">
          <Button variant="outline" size="sm" onClick={() => setDeleting(true)}>
            <Icon name="trash" /> Delete
          </Button>
        </div>
      </CardContent>
      <DeleteDialog open={deleting} onClose={() => setDeleting(false)} generation={generation} />
    </Card>
  );
}

function Detail({ generation }: { generation: ResumeGeneration }) {
  const terminal = isGenerationTerminal(generation.status);
  return (
    <div className="grid gap-6">
      <Header generation={generation} />
      {generation.provider.is_mock || generation.rephrasing_source === "none" ? (
        <Alert tone="warning" title="Demo mode — no AI rephrasing">
          No AI provider rewrote anything. Items were selected and ordered by rules, and all wording is copied
          from your verified profile.
        </Alert>
      ) : null}
      {!terminal ? <InProgress generation={generation} /> : null}
      {generation.status === "failed" ? (
        <Alert tone="danger" title="Tailoring failed" live="assertive">
          {generation.error?.message ?? "Something went wrong while preparing this resume."}
          {generation.error?.code ? (
            <span className="mt-1 block text-xs text-muted-foreground">
              Error code: {generation.error.code}
            </span>
          ) : null}
        </Alert>
      ) : null}
      {generation.quality ? <QualityBlockAlert quality={generation.quality} /> : null}
      {generation.decision ? (
        <Alert
          tone="info"
          title={generation.decision === "reuse_original" ? "Original kept" : "Why it was tailored"}
        >
          {generation.decision_reason || "No reason was given."}
        </Alert>
      ) : null}
      <div className="grid gap-6 2xl:grid-cols-[minmax(0,1fr)_22rem]">
        {/* Actions come first in reading order; on wide screens they sit in the right column. */}
        <aside aria-label="Actions" className="grid content-start gap-6 2xl:col-start-2 2xl:row-start-1">
          <Actions generation={generation} />
        </aside>
        <div className="grid min-w-0 content-start gap-6 2xl:col-start-1 2xl:row-start-1">
          {generation.document ? <Comparison generation={generation} /> : null}
          {terminal ? (
            <div className="grid gap-6 lg:grid-cols-2">
              <ChangeList generation={generation} />
              <div className="grid content-start gap-6">
                {generation.quality ? <QualityGatesPanel quality={generation.quality} /> : null}
              </div>
            </div>
          ) : null}
          {generation.keyword_coverage ? (
            <KeywordCoveragePanel coverage={generation.keyword_coverage} />
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function GenerationView({ id }: { id: string }) {
  const generation = useGeneration(id);
  if (generation.isPending) {
    return (
      <div
        className="mx-auto grid max-w-[96rem] gap-4"
        role="status"
        aria-label="Loading the tailored resume"
      >
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-6 w-1/3" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (generation.isError) {
    if (isApiError(generation.error) && generation.error.status === 404) {
      return (
        <div className="mx-auto max-w-xl">
          <EmptyState
            title="Tailored resume not found"
            description="It may have been deleted."
            action={
              <Link href={studioHref("tailored")} className={buttonClasses("outline")}>
                Back to tailored resumes
              </Link>
            }
          />
        </div>
      );
    }
    return (
      <div className="mx-auto max-w-3xl">
        <ErrorState
          error={generation.error}
          title="Could not load this tailored resume"
          onRetry={() => generation.refetch()}
          retrying={generation.isFetching}
        />
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-[96rem]">
      <Detail generation={generation.data} />
    </div>
  );
}
