import type { Metadata } from "next";

import { ActivityCenter } from "@/components/agents/activity-center";

export const metadata: Metadata = { title: "Agent Activity" };

export default function AgentsPage() {
  return <ActivityCenter />;
}
