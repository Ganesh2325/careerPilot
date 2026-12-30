"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { useSearchProfiles } from "@/hooks/preferences";
import { useResumes, useResumeVersion } from "@/hooks/resumes";
import { humanize, isExtractionTerminal } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type { SearchProfile } from "@/lib/types";

import { ErrorState } from "../common/query-state";
import { BoardSubscriptions } from "../integrations/board-subscriptions";
import { JobSourcesList } from "../integrations/job-sources-list";
import { BasicDetailsForm } from "../profile/basic-details-form";
import { CompaniesManager } from "../profile/companies-manager";
import { FactReview } from "../profile/fact-review";
import { SearchProfileEditor } from "../profile/search-profile-editor";
import { UploadDropzone } from "../resumes/upload-dropzone";
import { AutomationPanel } from "../settings/automation-panel";
import { ConsentsPanel } from "../settings/consents-panel";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { EmptyState } from "../ui/empty-state";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";

export function BasicsStep({ onDone }: { onDone: () => void }) {
  return <BasicDetailsForm submitLabel="Save and continue" onSaved={onDone} />;
}

export function ResumeStep({ onUploaded }: { onUploaded: (versionId: string) => void }) {
  const resumes = useResumes();
  const count = resumes.data?.length ?? 0;
  return (
    <div className="grid gap-4">
      {count > 0 ? (
        <Alert tone="info">
          You already have {count} resume{count === 1 ? "" : "s"} in Resume Studio. Upload another one, or
          continue.
        </Alert>
      ) : null}
      <UploadDropzone onUploaded={(result) => onUploaded(result.id)} />
    </div>
  );
}

/** Polls the version every 1.5 s (useResumeVersion) until analysis completes or fails. */
export function ExtractionStep({ versionId }: { versionId: string | null }) {
  const resumes = useResumes();
  const fallbackId =
    resumes.data?.find((r) => r.is_master)?.latest_version?.id ??
    resumes.data?.[0]?.latest_version?.id ??
    null;
  const id = versionId ?? fallbackId;
  const version = useResumeVersion(id);
  const qc = useQueryClient();
  const status = version.data?.extraction_status;
  const notified = useRef(false);

  useEffect(() => {
    if (status && isExtractionTerminal(status) && !notified.current) {
      notified.current = true;
      void qc.invalidateQueries({ queryKey: queryKeys.facts });
      void qc.invalidateQueries({ queryKey: queryKeys.resumes });
      void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
    }
  }, [status, qc]);

  if (!id) {
    if (resumes.isPending) return <Skeleton className="h-32" />;
    return (
      <EmptyState
        title="No resume uploaded yet"
        description="Go back to upload a resume, or skip this step and add your profile details by hand later."
      />
    );
  }
  if (version.isPending) return <Skeleton className="h-32" />;
  if (version.isError) return <ErrorState error={version.error} onRetry={() => version.refetch()} />;
  const v = version.data;

  if (v.extraction_status === "failed") {
    return (
      <Alert tone="danger" live="assertive" title="Analysis failed">
        {v.extraction_error_code ? `Reason: ${humanize(v.extraction_error_code)}. ` : ""}
        Go back and upload a different file (a text-based PDF or DOCX works best), or skip and add items
        yourself.
      </Alert>
    );
  }
  if (v.extraction_status === "completed") {
    return (
      <Alert tone="success" live="polite" title="Analysis complete">
        CareerPilot found {v.facts_imported} profile item{v.facts_imported === 1 ? "" : "s"} in{" "}
        {v.original_filename}. Review them in the next step.
      </Alert>
    );
  }
  return (
    <div className="grid gap-3" role="status" aria-live="polite">
      <p className="text-sm">
        {v.extraction_status === "pending" ? "Waiting to analyze" : "Analyzing"}{" "}
        <strong>{v.original_filename}</strong>…
      </p>
      <Progress value={null} label="Resume analysis in progress" />
      <p className="text-xs text-muted-foreground">
        This usually takes a few seconds. You can continue later; the analysis keeps running.
      </p>
    </div>
  );
}

export function ReviewStep() {
  return <FactReview />;
}

function pickProfile(list: SearchProfile[] | undefined): SearchProfile | null {
  if (!list?.length) return null;
  return list.find((p) => p.is_default) ?? list[0] ?? null;
}

export function PreferencesStep({ onDone }: { onDone: () => void }) {
  const profiles = useSearchProfiles();
  if (profiles.isPending) return <Skeleton className="h-96" />;
  if (profiles.isError) return <ErrorState error={profiles.error} onRetry={() => profiles.refetch()} />;
  const profile = pickProfile(profiles.data.results);
  return (
    <div className="grid gap-3">
      {profile ? (
        <p className="text-sm text-muted-foreground">
          Editing <strong className="text-foreground">{profile.name}</strong>. You can add more search
          profiles later in Career Profile → Preferences.
        </p>
      ) : null}
      <SearchProfileEditor
        key={profile?.id ?? "new"}
        profile={profile}
        sections="preferences"
        submitLabel="Save and continue"
        onSaved={onDone}
      />
    </div>
  );
}

export function CompaniesStep() {
  const profiles = useSearchProfiles();
  const profile = pickProfile(profiles.data?.results);
  return (
    <div className="grid gap-8">
      <section className="grid gap-3">
        <h3 className="text-sm font-semibold">Industries and company types</h3>
        {profiles.isPending ? (
          <Skeleton className="h-32" />
        ) : profiles.isError ? (
          <ErrorState error={profiles.error} onRetry={() => profiles.refetch()} />
        ) : profile ? (
          <SearchProfileEditor
            key={profile.id}
            profile={profile}
            sections="industries"
            submitLabel="Save industries"
          />
        ) : (
          <p className="text-sm text-muted-foreground">
            Create a search profile in the previous step to add industries.
          </p>
        )}
      </section>
      <section className="grid gap-3">
        <h3 className="text-sm font-semibold">Target and excluded companies</h3>
        <CompaniesManager />
      </section>
    </div>
  );
}

export function SourcesStep() {
  return (
    <div className="grid gap-8">
      <section className="grid gap-3">
        <h3 className="text-sm font-semibold">Available sources</h3>
        <JobSourcesList />
      </section>
      <section className="grid gap-3">
        <h3 className="text-sm font-semibold">Company job boards</h3>
        <p className="text-sm text-muted-foreground">
          Add Greenhouse, Lever, or Ashby boards of companies you like. You only need the board name; no
          account or password.
        </p>
        <BoardSubscriptions />
      </section>
    </div>
  );
}

export function PrivacyStep() {
  return (
    <div className="grid gap-8">
      <section className="grid gap-3">
        <h3 className="text-sm font-semibold">Consents</h3>
        <ConsentsPanel />
      </section>
      <section className="grid gap-3">
        <h3 className="text-sm font-semibold">Automation permissions</h3>
        <p className="text-sm text-muted-foreground">
          All off by default. Applications always need your approval before they are sent.
        </p>
        <AutomationPanel />
      </section>
    </div>
  );
}

export function FinishStep() {
  return (
    <div className="grid gap-4 text-sm">
      <p>Your workspace is ready. From the dashboard you can:</p>
      <ul className="grid gap-2">
        <li className="flex items-center gap-2">
          <Badge tone="success">Now</Badge> Run a job search in{" "}
          <Link href="/jobs" className="font-medium text-primary hover:underline">
            Discover Jobs
          </Link>
        </li>
        <li className="flex items-center gap-2">
          <Badge tone="success">Now</Badge> Keep your profile current in{" "}
          <Link href="/profile/review" className="font-medium text-primary hover:underline">
            Career Profile
          </Link>
        </li>
        <li className="flex items-center gap-2">
          <Badge tone="success">Now</Badge> Ask the{" "}
          <Link href="/assistant" className="font-medium text-primary hover:underline">
            AI Job Assistant
          </Link>{" "}
          for matched jobs with explanations
        </li>
      </ul>
    </div>
  );
}
