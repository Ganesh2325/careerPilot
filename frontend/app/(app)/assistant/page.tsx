import type { Metadata } from "next";

import { ComingSoon } from "@/components/common/coming-soon";

export const metadata: Metadata = { title: "AI Job Assistant" };

export default function Page() {
  return <ComingSoon feature="assistant" />;
}
