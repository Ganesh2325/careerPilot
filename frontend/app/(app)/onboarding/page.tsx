import type { Metadata } from "next";

import { PageHeader } from "@/components/common/page-header";
import { OnboardingWizard } from "@/components/onboarding/onboarding-wizard";

export const metadata: Metadata = { title: "Get started" };

export default function OnboardingPage() {
  return (
    <>
      <div className="mx-auto max-w-5xl">
        <PageHeader
          title="Set up your workspace"
          description="Nine short steps. Your progress is saved as you go, and fields marked * are required."
        />
      </div>
      <OnboardingWizard />
    </>
  );
}
