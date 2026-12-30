import type { Metadata } from "next";
import { Suspense } from "react";

import { ResumeStudio } from "@/components/resumes/resume-studio";
import { SkeletonList } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Resume Studio" };

// ResumeStudio reads the open tab from useSearchParams, which needs a Suspense boundary
// (docs/01-app/03-api-reference/04-functions/use-search-params.mdx).
export default function ResumesPage() {
  return (
    <Suspense fallback={<SkeletonList rows={3} label="Loading Resume Studio" />}>
      <ResumeStudio />
    </Suspense>
  );
}
