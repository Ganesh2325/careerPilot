import { LATER_PHASES_STAGE, STAGE_STATUS_LABELS } from "@/lib/agent-format";
import { cn } from "@/lib/cn";
import type { StageStatus, WorkflowStage } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Icon } from "../ui/icons";

function Marker({ status }: { status: StageStatus }) {
  const base = "relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2";
  switch (status) {
    case "completed":
      return (
        <span className={cn(base, "border-success bg-success text-background")}>
          <Icon name="check" className="h-3.5 w-3.5" />
        </span>
      );
    case "running":
      return (
        <span className={cn(base, "border-primary bg-background")}>
          <span className="h-2.5 w-2.5 rounded-full bg-primary motion-safe:animate-pulse" />
        </span>
      );
    case "failed":
      return (
        <span className={cn(base, "border-danger bg-danger text-background")}>
          <Icon name="x" className="h-3.5 w-3.5" />
        </span>
      );
    case "skipped":
      return (
        <span className={cn(base, "border-border bg-muted text-muted-foreground")}>
          <Icon name="minus" className="h-3.5 w-3.5" />
        </span>
      );
    case "pending":
      return <span className={cn(base, "border-border bg-background")} />;
  }
}

/** The workflow stages as a vertical stepper with live status. */
export function StageStepper({
  stages,
  laterPhase,
  className,
}: {
  stages: readonly WorkflowStage[];
  /** Phase shown on skipped later-phase stages. */
  laterPhase: number;
  className?: string;
}) {
  return (
    <ol aria-label="Workflow stages" className={cn("grid", className)}>
      {stages.map((stage, index) => {
        const last = index === stages.length - 1;
        const isLater = stage.key === LATER_PHASES_STAGE;
        return (
          <li
            key={stage.key}
            aria-current={stage.status === "running" ? "step" : undefined}
            className="relative flex gap-3 pb-3 last:pb-0"
          >
            {!last ? (
              <span
                aria-hidden="true"
                className={cn(
                  "absolute top-6 bottom-0 left-[11px] w-0.5",
                  stage.status === "completed" ? "bg-success/50" : "bg-border",
                )}
              />
            ) : null}
            <Marker status={stage.status} />
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 pt-0.5">
              <span
                className={cn(
                  "text-sm",
                  stage.status === "running" ? "font-semibold text-foreground" : "",
                  stage.status === "pending" || stage.status === "skipped" ? "text-muted-foreground" : "",
                )}
              >
                {stage.label}
              </span>
              <span className="sr-only">: {STAGE_STATUS_LABELS[stage.status]}</span>
              {stage.status === "skipped" ? (
                <Badge>{isLater ? `Phase ${laterPhase}+` : "Skipped"}</Badge>
              ) : null}
              {stage.status === "failed" ? <Badge tone="danger">Failed</Badge> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
