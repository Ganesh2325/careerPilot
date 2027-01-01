"use client";

import { useChangeAction } from "@/hooks/resumes";
import { isApiError } from "@/lib/api/errors";
import { cn } from "@/lib/cn";
import {
  changeKind,
  changeSourceLabel,
  changeTargetLabel,
  changeTypeLabel,
  orderedChanges,
  type HighlightKind,
} from "@/lib/resume-diff";
import type { ResumeChange, ResumeGeneration } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Icon, type IconName } from "../ui/icons";

const KIND_ICONS: Record<HighlightKind, IconName> = { moved: "move", rephrased: "edit", removed: "minus" };
const KIND_COLORS: Record<HighlightKind, string> = {
  moved: "bg-info-soft text-info",
  rephrased: "bg-warning-soft text-warning",
  removed: "bg-danger-soft text-danger",
};

function BeforeAfter({ change }: { change: ResumeChange }) {
  if (!change.before && !change.after) return null;
  return (
    <dl className="grid gap-1.5 rounded-lg bg-subtle p-3 text-sm sm:grid-cols-[4.5rem_minmax(0,1fr)]">
      {change.before ? (
        <>
          <dt className="text-xs font-medium text-muted-foreground">Before</dt>
          <dd className="whitespace-pre-wrap break-words">{change.before}</dd>
        </>
      ) : null}
      {change.after ? (
        <>
          <dt className="text-xs font-medium text-muted-foreground">After</dt>
          <dd className="whitespace-pre-wrap break-words">{change.after}</dd>
        </>
      ) : null}
    </dl>
  );
}

function notRevertibleMessage(error: unknown): string | null {
  return isApiError(error) && error.code === "not_revertible"
    ? "This change can no longer be undone. Regenerate the resume to start over."
    : null;
}

/** Every change in `order`, with revert/restore for revertible ones unless `readOnly`. */
export function ChangeList({
  generation,
  readOnly = false,
}: {
  generation: ResumeGeneration;
  readOnly?: boolean;
}) {
  const action = useChangeAction();
  const changes = orderedChanges(generation.changes);
  const pendingId = action.isPending ? action.variables?.changeId : null;
  const docs = { original: generation.original_document, tailored: generation.document };
  const reverted = changes.filter((c) => c.reverted).length;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Changes</CardTitle>
        <CardDescription>
          {changes.length === 0
            ? "No changes. The tailored resume matches the original."
            : `${changes.length} change${changes.length === 1 ? "" : "s"}${reverted ? `, ${reverted} reverted` : ""}. Each one only selects, orders, or rewords your verified items.`}
        </CardDescription>
      </CardHeader>
      {changes.length ? (
        <CardContent className="grid gap-3">
          {notRevertibleMessage(action.error) ? (
            <Alert tone="warning" title="Could not update the change" live="assertive">
              {notRevertibleMessage(action.error)}
            </Alert>
          ) : (
            <MutationError error={action.error} title="Could not update the change" />
          )}
          <ol className="grid gap-3">
            {changes.map((change) => {
              const kind = changeKind(change.type);
              const target = changeTargetLabel(change, docs);
              return (
                <li
                  key={change.id}
                  className={cn(
                    "grid gap-2 rounded-lg border border-border p-3",
                    change.reverted && "bg-subtle",
                  )}
                >
                  <div className="flex flex-wrap items-start gap-3">
                    <span
                      aria-hidden="true"
                      className={cn(
                        "flex h-7 w-7 shrink-0 items-center justify-center rounded-full",
                        KIND_COLORS[kind],
                      )}
                    >
                      <Icon name={KIND_ICONS[kind]} className="h-4 w-4" />
                    </span>
                    <div className="grid min-w-0 flex-1 gap-1">
                      <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                        <span className={cn(change.reverted && "text-muted-foreground line-through")}>
                          {changeTypeLabel(change.type)}
                        </span>
                        <Badge tone={change.source === "llm" ? "primary" : "neutral"}>
                          {change.source === "llm" ? <Icon name="sparkle" className="h-3 w-3" /> : null}
                          {changeSourceLabel(change.source)}
                        </Badge>
                        {change.reverted ? <Badge tone="warning">Reverted</Badge> : null}
                      </p>
                      {target ? <p className="text-xs text-muted-foreground">{target}</p> : null}
                      {change.reason ? <p className="text-sm">{change.reason}</p> : null}
                    </div>
                    {change.revertible && !readOnly ? (
                      <Button
                        size="sm"
                        variant="outline"
                        loading={pendingId === change.id}
                        disabled={action.isPending}
                        onClick={() =>
                          action.mutate({
                            id: generation.id,
                            changeId: change.id,
                            action: change.reverted ? "restore" : "revert",
                          })
                        }
                        aria-label={`${change.reverted ? "Restore" : "Revert"}: ${changeTypeLabel(change.type)}${target ? `, ${target}` : ""}`}
                      >
                        <Icon name={change.reverted ? "refresh" : "undo"} />
                        {change.reverted ? "Restore" : "Revert"}
                      </Button>
                    ) : null}
                  </div>
                  <BeforeAfter change={change} />
                </li>
              );
            })}
          </ol>
        </CardContent>
      ) : null}
    </Card>
  );
}
