import type { Metadata } from "next";

import { JobDetailView } from "@/components/jobs/job-detail-view";

export const metadata: Metadata = { title: "Job details" };

// In Next.js 15+ `params` is a Promise (docs/01-app/03-api-reference/03-file-conventions/page.mdx).
export default async function JobDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <JobDetailView id={id} />;
}
