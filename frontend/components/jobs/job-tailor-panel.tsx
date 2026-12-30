"use client";

import { useRouter } from "next/navigation";

import { useProfile } from "@/hooks/profile";
import { useGenerations, useTailorResume } from "@/hooks/resumes";

import { ErrorState } from "../common/query-state";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { SkeletonList } from "../ui/skeleton";
import { GenerationList } from "../resumes/generation-badges";
import { TailorError, TailorOptionsForm } from "../resumes/tailor-options";

/** "Tailor resume for this job" plus the job's existing generations (`generations/?job_id=`). */
export function JobTailorPanel({ jobId }: { jobId: string }) {
  const router = useRouter();
  const tailor = useTailorResume();
  const profile = useProfile();
  const generations = useGenerations({ job_id: jobId, page: 1 });
  const profileLimit = profile.data?.resume_page_limit ?? null;

  return (
    <Card id="tailor" className="scroll-mt-20">
      <CardHeader>
        <CardTitle>Tailored resumes</CardTitle>
        <CardDescription>
          Build a version of your resume for this job from your verified profile only. Nothing you have not
          verified is added.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div className="grid gap-2">
          <TailorOptionsForm
            initialPageLimit={null}
            initialPageSize={null}
            allowDefault
            submitLabel="Tailor resume for this job"
            pending={tailor.isPending}
            onSubmit={(choice) =>
              tailor.mutate(
                { job_id: jobId, ...choice },
                { onSuccess: (g) => router.push(`/resumes/tailor/${encodeURIComponent(g.id)}`) },
              )
            }
          />
          <p className="text-xs text-muted-foreground">
            {profileLimit
              ? `Profile default: ${profileLimit} page${profileLimit === 1 ? "" : "s"}.`
              : "Profile default: set by the server when your profile has no page limit."}{" "}
            If a resume with the same options already exists, it opens instead of a new one.
          </p>
          <TailorError error={tailor.error} />
        </div>
        {generations.isPending ? (
          <SkeletonList rows={2} label="Loading tailored resumes for this job" />
        ) : generations.isError ? (
          <ErrorState
            error={generations.error}
            title="Could not load tailored resumes"
            onRetry={() => generations.refetch()}
            retrying={generations.isFetching}
          />
        ) : generations.data.results.length === 0 ? (
          <p className="text-sm text-muted-foreground">No tailored resumes for this job yet.</p>
        ) : (
          <GenerationList
            items={generations.data.results}
            showJob={false}
            label="Tailored resumes for this job"
          />
        )}
      </CardContent>
    </Card>
  );
}
