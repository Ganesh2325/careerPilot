import type { Metadata } from "next";
import { Suspense } from "react";

import { AssistantView } from "@/components/assistant/assistant-view";
import { SkeletonList } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "AI Job Assistant" };

// AssistantView reads the open conversation from useSearchParams, which needs a Suspense boundary
// (docs/01-app/03-api-reference/04-functions/use-search-params.mdx).
export default function AssistantPage() {
  return (
    <Suspense fallback={<SkeletonList rows={3} label="Loading the assistant" />}>
      <AssistantView />
    </Suspense>
  );
}
