import type { Metadata } from "next";

import { ResumeStudio } from "@/components/resumes/resume-studio";

export const metadata: Metadata = { title: "Resume Studio" };

export default function ResumesPage() {
  return <ResumeStudio />;
}
