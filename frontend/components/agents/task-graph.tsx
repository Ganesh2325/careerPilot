"use client";

import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";

import { useRetryTask } from "@/hooks/agent";
import { formatDuration, formatPreview, formatTokens, STAGE_STATUS_LABELS } from "@/lib/agent-format";
import { cn } from "@/lib/cn";
import type { AgentTask, WorkflowStage } from "@/lib/types";

import { MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Icon } from "../ui/icons";
import { TaskStatusBadge } from "./badges";

interface Column {
  key: string;
  label: string;
  status: WorkflowStage["status"] | null;
  tasks: AgentTask[];
}

/** Tasks grouped by stage, in stage order; stages unknown to the stage list are appended. */
function columnsFor(stages: readonly WorkflowStage[], tasks: readonly AgentTask[]): Column[] {
  const columns: Column[] = stages.map((s) => ({ key: s.key, label: s.label, status: s.status, tasks: [] }));
  for (const task of tasks) {
    let column = columns.find((c) => c.key === task.stage);
    if (!column) {
      column = { key: task.stage, label: task.stage.replace(/_/g, " "), status: null, tasks: [] };
      columns.push(column);
    }
    column.tasks.push(task);
  }
  return columns.filter((c) => c.tasks.length > 0);
}

export function LlmUsageBadge({ llm }: { llm: AgentTask["llm"] }) {
  if (!llm) return null;
  const tokens = llm.input_tokens + llm.output_tokens;
  return (
    <Badge
      tone={llm.is_mock ? "warning" : "primary"}
      title={`${formatTokens(llm.input_tokens)} input and ${formatTokens(llm.output_tokens)} output tokens`}
    >
      <Icon name="sparkle" className="h-3 w-3" />
      {llm.is_mock ? "Mock AI" : llm.model} · {formatTokens(tokens)} tokens
    </Badge>
  );
}

function TaskCard({
  task,
  titles,
  registerRef,
}: {
  task: AgentTask;
  titles: Map<string, string>;
  registerRef: (id: string, el: HTMLElement | null) => void;
}) {
  const retry = useRetryTask();
  const preview = task.output_preview ? formatPreview(task.output_preview) : null;
  const deps = task.depends_on.map((id) => titles.get(id) ?? "an earlier task");
  return (
    <article
      ref={(el) => registerRef(task.id, el)}
      id={`task-${task.id}`}
      aria-labelledby={`task-${task.id}-title`}
      className={cn(
        "relative z-10 grid gap-2 rounded-lg border bg-card p-3 text-sm shadow-xs",
        task.status === "running"
          ? "border-primary/60"
          : task.status === "failed"
            ? "border-danger/50"
            : "border-border",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="grid min-w-0 gap-0.5">
          <p className="truncate text-xs text-muted-foreground">{task.agent_title}</p>
          <h4 id={`task-${task.id}-title`} className="font-medium leading-snug">
            {task.title}
          </h4>
        </div>
        <TaskStatusBadge status={task.status} />
      </div>
      <p className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
        <span>
          Attempt {task.attempt} of {task.max_attempts}
        </span>
        <span>
          <Icon name="clock" className="inline h-3 w-3" /> {formatDuration(task.duration_ms)}
        </span>
      </p>
      {task.summary ? <p className="text-sm text-foreground/90">{task.summary}</p> : null}
      <LlmUsageBadge llm={task.llm} />
      {deps.length ? (
        <p className="text-xs text-muted-foreground">
          <span className="font-medium">After:</span> {deps.join(", ")}
        </p>
      ) : null}
      {task.error ? (
        <Alert tone="danger" title={task.error.code}>
          <p>{task.error.message}</p>
          {task.status === "failed" && !task.error.retryable ? (
            <p className="mt-1 text-xs text-muted-foreground">
              The agent marked this error as not retryable; a retry may fail the same way.
            </p>
          ) : null}
        </Alert>
      ) : null}
      {task.status === "failed" ? (
        <div className="grid gap-2">
          <MutationError error={retry.error} title="Could not retry" />
          <Button size="sm" variant="outline" loading={retry.isPending} onClick={() => retry.mutate(task.id)}>
            <Icon name="refresh" /> Retry
          </Button>
        </div>
      ) : null}
      {preview ? (
        <details className="group rounded-md border border-border">
          <summary className="cursor-pointer px-2 py-1 text-xs font-medium text-muted-foreground hover:text-foreground">
            Output preview
          </summary>
          <pre className="max-h-64 overflow-auto border-t border-border bg-muted p-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-words">
            {preview.text}
          </pre>
          {preview.truncated ? (
            <p className="px-2 py-1 text-xs text-muted-foreground">Preview shortened for display.</p>
          ) : null}
        </details>
      ) : null}
    </article>
  );
}

interface Edge {
  id: string;
  d: string;
  done: boolean;
}

/**
 * Task graph: one column per stage, a card per task, and SVG connectors from each dependency to
 * its dependent task. Edges are measured from the rendered cards (ResizeObserver) and only drawn
 * between cards that sit side by side; on narrow screens the columns stack and the "After:" line
 * on each card carries the dependency information (it is also what screen readers get).
 */
export function TaskGraph({
  stages,
  tasks,
}: {
  stages: readonly WorkflowStage[];
  tasks: readonly AgentTask[];
}) {
  const columns = useMemo(() => columnsFor(stages, tasks), [stages, tasks]);
  const titles = useMemo(() => new Map(tasks.map((t) => [t.id, t.title])), [tasks]);
  const container = useRef<HTMLDivElement>(null);
  const cards = useRef(new Map<string, HTMLElement>());
  const [edges, setEdges] = useState<Edge[]>([]);
  const [size, setSize] = useState({ width: 0, height: 0 });

  const registerRef = useCallback((id: string, el: HTMLElement | null) => {
    if (el) cards.current.set(id, el);
    else cards.current.delete(id);
  }, []);

  useLayoutEffect(() => {
    const root = container.current;
    if (!root) return;
    function measure() {
      if (!root) return;
      const box = root.getBoundingClientRect();
      const next: Edge[] = [];
      for (const task of tasks) {
        const target = cards.current.get(task.id)?.getBoundingClientRect();
        if (!target) continue;
        for (const depId of task.depends_on) {
          const source = cards.current.get(depId)?.getBoundingClientRect();
          if (!source || source.right > target.left) continue;
          const x1 = source.right - box.left;
          const y1 = source.top + Math.min(28, source.height / 2) - box.top;
          const x2 = target.left - box.left;
          const y2 = target.top + Math.min(28, target.height / 2) - box.top;
          const bend = Math.max(16, (x2 - x1) / 2);
          const dep = tasks.find((t) => t.id === depId);
          next.push({
            id: `${depId}->${task.id}`,
            d: `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`,
            done: dep?.status === "completed" || dep?.status === "skipped",
          });
        }
      }
      setEdges(next);
      setSize({ width: root.scrollWidth, height: root.scrollHeight });
    }
    measure();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    observer?.observe(root);
    // Expanding an output preview moves the cards below it without resizing the container.
    for (const card of cards.current.values()) observer?.observe(card);
    return () => observer?.disconnect();
  }, [tasks, columns]);

  if (tasks.length === 0) {
    return <p className="text-sm text-muted-foreground">No tasks have been planned yet.</p>;
  }

  return (
    <div className="overflow-x-auto pb-2">
      <div
        ref={container}
        className="relative grid w-full gap-6 lg:w-max lg:min-w-full lg:auto-cols-[minmax(15rem,17rem)] lg:grid-flow-col lg:gap-10"
      >
        <svg
          aria-hidden="true"
          className="pointer-events-none absolute top-0 left-0 hidden lg:block"
          width={size.width}
          height={size.height}
        >
          <defs>
            <marker
              id="task-arrow"
              viewBox="0 0 8 8"
              refX="7"
              refY="4"
              markerWidth="6"
              markerHeight="6"
              orient="auto"
            >
              <path d="M0 0 8 4 0 8Z" className="fill-muted-foreground" />
            </marker>
          </defs>
          {edges.map((edge) => (
            <path
              key={edge.id}
              d={edge.d}
              fill="none"
              strokeWidth={1.5}
              markerEnd="url(#task-arrow)"
              strokeDasharray={edge.done ? undefined : "4 3"}
              className={edge.done ? "stroke-success/70" : "stroke-muted-foreground/60"}
            />
          ))}
        </svg>
        {columns.map((column) => (
          <section
            key={column.key}
            aria-label={`Stage: ${column.label}`}
            className="grid content-start gap-3"
          >
            <h3 className="flex flex-wrap items-center gap-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              {column.label}
              {column.status ? (
                <span className="font-normal normal-case">· {STAGE_STATUS_LABELS[column.status]}</span>
              ) : null}
            </h3>
            {column.tasks.map((task) => (
              <TaskCard key={task.id} task={task} titles={titles} registerRef={registerRef} />
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
