"use client";

import { useEffect, useMemo, useRef } from "react";

import { cn } from "@/lib/cn";
import { spanContains } from "@/lib/facts";
import { numberedLines } from "@/lib/format";
import type { SourceSpan } from "@/lib/types";

/** Extracted resume text with 1-based line numbers. Lines inside `highlight` are marked and scrolled into view. */
export function TextViewer({
  text,
  highlight,
  label,
}: {
  text: string;
  highlight: SourceSpan | null;
  label: string;
}) {
  const lines = useMemo(() => numberedLines(text), [text]);
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!highlight) return;
    const el = container.current?.querySelector<HTMLElement>(
      `[data-line="${Math.min(highlight.start_line, highlight.end_line)}"]`,
    );
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight]);

  if (!lines.length) {
    return <p className="text-sm text-muted-foreground">No text was extracted from this file.</p>;
  }

  return (
    <div
      ref={container}
      role="region"
      aria-label={label}
      tabIndex={0}
      className="max-h-[32rem] overflow-auto rounded-lg border border-border bg-subtle font-mono text-[13px] leading-6 focus-visible:outline-2 focus-visible:outline-ring"
    >
      <ol className="min-w-full py-2">
        {lines.map((line) => {
          const marked = spanContains(highlight, line.number);
          return (
            <li key={line.number} data-line={line.number} className={cn("flex", marked && "bg-highlight")}>
              <span
                aria-hidden="true"
                className="w-12 shrink-0 select-none pr-3 text-right text-muted-foreground tabular-nums"
              >
                {line.number}
              </span>
              <span className="whitespace-pre-wrap break-words pr-4">
                {marked ? <span className="sr-only">Highlighted: </span> : null}
                {line.text || "\u00a0"}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
