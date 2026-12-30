import type { Metadata } from "next";

import { ComingSoon } from "@/components/common/coming-soon";

export const metadata: Metadata = { title: "Agent Activity" };

export default function Page() {
  return <ComingSoon feature="agents" />;
}
