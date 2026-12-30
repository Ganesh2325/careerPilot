import type { Metadata } from "next";

import { GenerationView } from "@/components/resumes/generation-view";

export const metadata: Metadata = { title: "Tailored resume" };

// In Next.js 15+ `params` is a Promise (docs/01-app/03-api-reference/03-file-conventions/page.mdx).
export default async function TailoredResumePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <GenerationView id={id} />;
}
