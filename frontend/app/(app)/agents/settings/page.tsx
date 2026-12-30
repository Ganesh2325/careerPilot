import type { Metadata } from "next";

import { OrchestratorSettings } from "@/components/agents/orchestrator-settings";

export const metadata: Metadata = { title: "Orchestrator settings" };

export default function OrchestratorSettingsPage() {
  return <OrchestratorSettings />;
}
