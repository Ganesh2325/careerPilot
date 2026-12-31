// The 9-step onboarding wizard. Progress is stored with PATCH /profile/onboarding/ {step, completed}.

export const ONBOARDING_STEP_COUNT = 9;

export type OnboardingStepId =
  | "basics"
  | "resume"
  | "extraction"
  | "review"
  | "preferences"
  | "companies"
  | "sources"
  | "privacy"
  | "finish";

export interface OnboardingStep {
  number: number;
  id: OnboardingStepId;
  title: string;
  description: string;
}

export const ONBOARDING_STEPS: readonly OnboardingStep[] = [
  {
    number: 1,
    id: "basics",
    title: "Basic details",
    description: "Your name and how recruiters can reach you.",
  },
  {
    number: 2,
    id: "resume",
    title: "Upload your resume",
    description: "PDF, DOCX, or TXT up to 5 MB.",
  },
  {
    number: 3,
    id: "extraction",
    title: "Analyze your resume",
    description: "CareerPilot reads the text and lists what it found.",
  },
  {
    number: 4,
    id: "review",
    title: "Review your profile",
    description: "Confirm or correct each item. Only verified items are ever used.",
  },
  {
    number: 5,
    id: "preferences",
    title: "Career preferences",
    description: "Target roles, locations, work modes, and salary.",
  },
  {
    number: 6,
    id: "companies",
    title: "Industries and companies",
    description: "Industries you like and companies to target or avoid.",
  },
  {
    number: 7,
    id: "sources",
    title: "Discovery sources",
    description: "Where CareerPilot looks for jobs. Free sources are already on.",
  },
  {
    number: 8,
    id: "privacy",
    title: "Privacy and automation",
    description: "What CareerPilot may do for you. Everything is off by default.",
  },
  {
    number: 9,
    id: "finish",
    title: "Finish",
    description: "You are ready to start.",
  },
];

export function clampStep(step: number): number {
  if (!Number.isFinite(step)) return 1;
  return Math.min(ONBOARDING_STEP_COUNT, Math.max(1, Math.trunc(step)));
}

export function stepByNumber(step: number): OnboardingStep {
  const found = ONBOARDING_STEPS[clampStep(step) - 1];
  if (!found) throw new Error(`No onboarding step ${step}`);
  return found;
}

export function nextStep(step: number): number {
  return clampStep(step + 1);
}

export function previousStep(step: number): number {
  return clampStep(step - 1);
}

export function isLastStep(step: number): boolean {
  return clampStep(step) === ONBOARDING_STEP_COUNT;
}

/** Where to resume: the saved step, or the finish step once onboarding is completed. */
export function initialStep(savedStep: number, completed: boolean): number {
  return completed ? ONBOARDING_STEP_COUNT : clampStep(savedStep);
}

/** 0-100 for the progress bar; step 1 shows as started, the last step as complete. */
export function progressPercent(step: number): number {
  return Math.round(((clampStep(step) - 1) / (ONBOARDING_STEP_COUNT - 1)) * 100);
}

/** The step to persist when moving: never move the saved pointer backwards. */
export function stepToPersist(savedStep: number, targetStep: number): number {
  return Math.max(clampStep(savedStep), clampStep(targetStep));
}

/** Step id -> what is still missing, as reported by the server. */
export type MissingByStep = Partial<Record<OnboardingStepId, string[]>>;

export function missingFor(missing: MissingByStep | undefined, step: number): string[] {
  return missing?.[stepByNumber(step).id] ?? [];
}

/** The furthest step that can be opened: every step before it is complete. */
export function furthestOpenStep(missing: MissingByStep): number {
  const blocked = ONBOARDING_STEPS.find((s) => (missing[s.id]?.length ?? 0) > 0);
  return blocked ? blocked.number : ONBOARDING_STEP_COUNT;
}
