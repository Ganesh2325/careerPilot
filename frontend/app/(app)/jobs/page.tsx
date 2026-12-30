import type { Metadata } from "next";
import { Suspense } from "react";

import { JobsView } from "@/components/jobs/jobs-view";
import { SkeletonList } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Discover Jobs" };

// JobsView syncs filters with useSearchParams, which needs a Suspense boundary
// (docs/01-app/03-api-reference/04-functions/use-search-params.mdx).
export default function JobsPage() {
  return (
    <Suspense fallback={<SkeletonList rows={4} label="Loading jobs" />}>
      <JobsView />
    </Suspense>
  );
}
