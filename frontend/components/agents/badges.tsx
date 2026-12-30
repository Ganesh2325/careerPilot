import {
  AGENT_KIND_LABELS,
  providerLabel,
  TASK_STATUS_LABELS,
  taskTone,
  WORKFLOW_STATUS_LABELS,
  workflowTone,
} from "@/lib/agent-format";
import type { LiveState } from "@/hooks/agent";
import type { AgentKind, TaskStatus, WorkflowStatus, WorkflowSummary } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Icon } from "../ui/icons";

export function WorkflowStatusBadge({ status }: { status: WorkflowStatus }) {
  return <Badge tone={workflowTone(status)}>{WORKFLOW_STATUS_LABELS[status] ?? status}</Badge>;
}

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  return <Badge tone={taskTone(status)}>{TASK_STATUS_LABELS[status] ?? status}</Badge>;
}

export function ProviderBadge({ provider }: { provider: WorkflowSummary["provider"] }) {
  const { label, tone } = providerLabel(provider);
  return (
    <Badge
      tone={tone}
      title={provider.is_mock ? "Responses come from the built-in mock provider." : undefined}
    >
      <Icon name="sparkle" className="h-3 w-3" />
      {label}
    </Badge>
  );
}

const KIND_TONES: Record<AgentKind, "neutral" | "primary" | "info"> = {
  deterministic: "neutral",
  llm: "primary",
  hybrid: "info",
};

export function AgentKindBadge({ kind }: { kind: AgentKind }) {
  return <Badge tone={KIND_TONES[kind] ?? "neutral"}>{AGENT_KIND_LABELS[kind] ?? kind}</Badge>;
}

const LIVE_LABELS: Record<LiveState, string | null> = {
  idle: null,
  connecting: "Connecting…",
  streaming: "Live",
  reconnecting: "Reconnecting…",
  polling: "Updating every 1.5 s",
  ended: null,
  error: "Live updates stopped",
};

/** How the page is receiving updates. Hidden once the workflow has finished. */
export function LiveIndicator({ state }: { state: LiveState }) {
  const label = LIVE_LABELS[state];
  if (!label) return null;
  const tone = state === "error" ? "danger" : state === "streaming" ? "success" : "neutral";
  return (
    <Badge tone={tone}>
      <span
        aria-hidden="true"
        className={
          state === "streaming"
            ? "h-1.5 w-1.5 rounded-full bg-success motion-safe:animate-pulse"
            : "h-1.5 w-1.5 rounded-full bg-current opacity-60"
        }
      />
      {label}
    </Badge>
  );
}

/** "Parsed by AI" or "Parsed by rules" for the interpreted request. */
export function IntentSourceBadge({ source }: { source: WorkflowSummary["intent_source"] }) {
  if (!source) return null;
  return source === "llm" ? (
    <Badge tone="primary">Parsed by AI</Badge>
  ) : (
    <Badge tone="neutral">Parsed by rules</Badge>
  );
}
