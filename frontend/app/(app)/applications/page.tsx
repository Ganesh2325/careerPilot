import type { Metadata } from "next";
import { Suspense } from "react";

import { ApplicationsView } from "@/components/applications/applications-view";
import { SkeletonList } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "My Applications" };

// ApplicationsView syncs filters with useSearchParams, which needs a Suspense boundary.
export default function ApplicationsPage() {
  return (
    <Suspense fallback={<SkeletonList rows={4} label="Loading applications" />}>
      <ApplicationsView />
    </Suspense>
  );
}
