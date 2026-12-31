"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { useOnboardingStatus, useProfile, useSaveOnboarding } from "@/hooks/profile";
import { cn } from "@/lib/cn";
import {
  furthestOpenStep,
  initialStep,
  isLastStep,
  missingFor,
  nextStep,
  ONBOARDING_STEP_COUNT,
  ONBOARDING_STEPS,
  previousStep,
  progressPercent,
  stepByNumber,
  stepToPersist,
} from "@/lib/onboarding";
import type { CandidateProfile } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Card, CardContent } from "../ui/card";
import { Icon } from "../ui/icons";
import { Progress } from "../ui/progress";
import { Skeleton } from "../ui/skeleton";
import {
  BasicsStep,
  CompaniesStep,
  ExtractionStep,
  FinishStep,
  PreferencesStep,
  PrivacyStep,
  ResumeStep,
  ReviewStep,
  SourcesStep,
} from "./onboarding-steps";

function Wizard({ profile }: { profile: CandidateProfile }) {
  const router = useRouter();
  const save = useSaveOnboarding();
  const [step, setStep] = useState(() => initialStep(profile.onboarding_step, profile.onboarding_completed));
  const status = useOnboardingStatus();
  const [versionId, setVersionId] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const firstRender = useRef(true);
  const saved = profile.onboarding_step;
  const current = stepByNumber(step);
  const missing = status.data?.missing;
  const incomplete = missingFor(missing, step);
  const openUpTo = missing ? furthestOpenStep(missing) : step;

  // Never leave the user on a step past an unfinished one.
  useEffect(() => {
    if (missing && !profile.onboarding_completed && step > openUpTo) setStep(openUpTo);
  }, [missing, openUpTo, step, profile.onboarding_completed]);

  // Move focus to the new step's heading so keyboard and screen reader users start there.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    heading.current?.focus();
  }, [step]);

  function goTo(target: number) {
    const persist = stepToPersist(saved, target);
    setStep(target);
    if (persist > saved && !profile.onboarding_completed) save.mutate({ step: persist });
  }

  function finish() {
    save.mutate(
      { step: ONBOARDING_STEP_COUNT, completed: true },
      { onSuccess: () => router.push("/dashboard") },
    );
  }

  // Steps with their own submit button advance from their onSaved callback.
  const ownSubmit = current.id === "basics" || current.id === "preferences";

  return (
    <div className="mx-auto grid max-w-5xl gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <nav aria-label="Onboarding steps" className="hidden lg:block">
        <ol className="grid gap-1">
          {ONBOARDING_STEPS.map((s) => {
            const reachable = s.number <= openUpTo || profile.onboarding_completed;
            const done = s.number < Math.min(openUpTo, Math.max(saved, step)) || profile.onboarding_completed;
            return (
              <li key={s.number}>
                <button
                  type="button"
                  disabled={!reachable}
                  aria-current={s.number === step ? "step" : undefined}
                  onClick={() => setStep(s.number)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-60",
                    s.number === step
                      ? "bg-accent font-medium text-accent-foreground"
                      : "text-muted-foreground hover:bg-muted",
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs",
                      done ? "border-primary bg-primary text-primary-foreground" : "border-border",
                    )}
                  >
                    {done ? <Icon name="check" className="h-3.5 w-3.5" /> : s.number}
                  </span>
                  {s.title}
                  {done ? <span className="sr-only"> (done)</span> : null}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <div className="grid content-start gap-4">
        <div className="grid gap-2">
          <p className="text-xs font-medium text-muted-foreground">
            Step {step} of {ONBOARDING_STEP_COUNT}
          </p>
          <Progress value={progressPercent(step)} label="Onboarding progress" />
        </div>
        <Card>
          <CardContent className="grid gap-6 pt-6">
            <div className="grid gap-1">
              <h2
                ref={heading}
                tabIndex={-1}
                className="text-xl font-semibold tracking-tight focus:outline-none"
              >
                {current.title}
              </h2>
              <p className="text-sm text-muted-foreground">{current.description}</p>
            </div>
            <MutationError error={save.error} title="Could not save your progress" />

            {current.id === "basics" ? <BasicsStep onDone={() => goTo(nextStep(step))} /> : null}
            {current.id === "resume" ? (
              <ResumeStep
                onUploaded={(id) => {
                  setVersionId(id);
                  goTo(nextStep(step));
                }}
              />
            ) : null}
            {current.id === "extraction" ? <ExtractionStep versionId={versionId} /> : null}
            {current.id === "review" ? <ReviewStep /> : null}
            {current.id === "preferences" ? <PreferencesStep onDone={() => goTo(nextStep(step))} /> : null}
            {current.id === "companies" ? <CompaniesStep /> : null}
            {current.id === "sources" ? <SourcesStep /> : null}
            {current.id === "privacy" ? <PrivacyStep /> : null}
            {current.id === "finish" ? <FinishStep /> : null}

            {incomplete.length && !ownSubmit ? (
              <p role="status" className="text-sm text-muted-foreground">
                <span className="text-danger">*</span> Required to continue: {incomplete.join(", ")}
              </p>
            ) : null}
            <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
              {step > 1 ? (
                <Button variant="ghost" onClick={() => setStep(previousStep(step))}>
                  <Icon name="chevronLeft" /> Back
                </Button>
              ) : null}
              <div className="ml-auto flex flex-wrap gap-2">
                {isLastStep(step) ? (
                  <Button
                    onClick={finish}
                    loading={save.isPending}
                    disabled={openUpTo < ONBOARDING_STEP_COUNT}
                  >
                    Go to dashboard
                  </Button>
                ) : !ownSubmit ? (
                  <Button onClick={() => goTo(nextStep(step))} disabled={!missing || incomplete.length > 0}>
                    Continue <Icon name="chevronRight" />
                  </Button>
                ) : null}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export function OnboardingWizard() {
  const profile = useProfile();
  if (profile.isPending) return <Skeleton className="mx-auto h-96 max-w-5xl" />;
  if (profile.isError) return <ErrorState error={profile.error} onRetry={() => profile.refetch()} />;
  return <Wizard profile={profile.data} />;
}
