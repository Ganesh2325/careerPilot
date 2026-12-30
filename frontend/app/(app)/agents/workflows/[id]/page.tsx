import type { Metadata } from "next";

import { WorkflowDetailView } from "@/components/agents/workflow-detail-view";

export const metadata: Metadata = { title: "Workflow" };

// In Next.js 15+ `params` is a Promise (docs/01-app/03-api-reference/03-file-conventions/page.mdx).
export default async function WorkflowPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <WorkflowDetailView id={id} />;
}
