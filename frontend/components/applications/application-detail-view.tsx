"use client";

import Link from "next/link";
import { useState } from "react";

import { useApplication, useApplicationCommand } from "@/hooks/applications";
import { buildAnswers, can } from "@/lib/applications";
import { isApiError } from "@/lib/api/errors";
import type { ApplicationDetail } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { SkeletonList } from "../ui/skeleton";
import { ApprovalPanel } from "./approval-panel";
import { CloseActions } from "./close-actions";
import { CoverLetterPanel } from "./cover-letter-panel";
import { HistoryPanel } from "./history-panel";
import { ListingPanel } from "./listing-panel";
import { NotesPanel } from "./notes-panel";
import { MatchPanel, SummaryPanel } from "./overview-panel";
import { PreparationAlert } from "./preparation-alert";
import { QuestionsPanel, type AnswerDrafts } from "./questions-panel";
import { QualityPanel, ReadinessPanel } from "./readiness-panel";
import { ResumePanel } from "./resume-panel";
import { StatusBadge } from "./status-badge";
import { SubmissionPanel } from "./submission-panel";

function Detail({ application: a }: { application: ApplicationDetail }) {
  const prepare = useApplicationCommand(a.id);
  // Drafts live here so that approval can be blocked while something is unsaved.
  const [letterDraft, setLetterDraft] = useState<string | null>(null);
  const [answerDrafts, setAnswerDrafts] = useState<AnswerDrafts>({});
  const pendingAnswers = buildAnswers(a.questions, answerDrafts);
  const unsaved =
    (can(a, "edit_cover_letter") && letterDraft !== null && letterDraft !== (a.cover_letter?.text ?? "")) ||
    (can(a, "edit_answers") &&
      (pendingAnswers.answers.length > 0 || Object.keys(pendingAnswers.errors).length > 0));

  return (
    <div className="grid gap-4">
      <div className="grid gap-2">
        <Link href="/applications" className="text-sm text-muted-foreground hover:text-foreground">
          All applications
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight break-words">{a.job_title}</h1>
        <p className="font-medium">{a.company_name}</p>
        <div role="group" aria-label="Application status">
          <StatusBadge status={a.status} />
        </div>
      </div>
      {a.duplicate_warning ? (
        <Alert tone="warning" title="Possible duplicate">
          {a.duplicate_warning}
        </Alert>
      ) : null}
      <ListingPanel application={a} />
      <PreparationAlert application={a} />
      {a.status === "preparing" && !a.preparation?.stale ? (
        <Alert tone="info" title="Preparing your application" live="polite">
          This page updates automatically.
        </Alert>
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-2">
        {can(a, "prepare") ? (
          <Button loading={prepare.isPending} onClick={() => prepare.mutate({ type: "prepare" })}>
            Prepare documents and answers
          </Button>
        ) : null}
        <CloseActions application={a} />
      </div>
      <MutationError error={prepare.error} title="Could not prepare the application" />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="grid content-start gap-4">
          <ResumePanel application={a} />
          <CoverLetterPanel application={a} draft={letterDraft} onDraftChange={setLetterDraft} />
          <QuestionsPanel application={a} drafts={answerDrafts} onDraftsChange={setAnswerDrafts} />
          <QualityPanel application={a} />
          <ApprovalPanel application={a} unsaved={unsaved} />
          <SubmissionPanel application={a} />
        </div>
        <aside className="grid content-start gap-4">
          <SummaryPanel application={a} />
          <ReadinessPanel application={a} />
          <MatchPanel application={a} />
          <NotesPanel application={a} />
          <HistoryPanel application={a} />
        </aside>
      </div>
    </div>
  );
}

export function ApplicationDetailView({ id }: { id: string }) {
  const application = useApplication(id);
  if (application.isPending) return <SkeletonList rows={5} label="Loading application" />;
  // A failed background refetch keeps the last server data on screen, with a warning.
  if (!application.data) {
    if (isApiError(application.error) && application.error.status === 404) {
      return (
        <EmptyState
          title="Application not found"
          action={
            <Link href="/applications" className={buttonClasses("outline")}>
              Back to applications
            </Link>
          }
        />
      );
    }
    return (
      <ErrorState
        error={application.error}
        title="Could not load this application"
        onRetry={() => application.refetch()}
      />
    );
  }
  return (
    <div className="mx-auto grid max-w-6xl gap-4">
      {application.isError ? (
        <ErrorState
          error={application.error}
          title="Could not refresh this application"
          onRetry={() => application.refetch()}
          retrying={application.isFetching}
        />
      ) : null}
      <Detail application={application.data} />
    </div>
  );
}
