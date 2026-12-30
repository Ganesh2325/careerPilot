"use client";

import { useMemo, useState } from "react";

import { pageCountLabel } from "@/lib/generation";
import { buildHighlights, HIGHLIGHT_LABELS, type HighlightKind } from "@/lib/resume-diff";
import type { ResumeGeneration } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Switch } from "../ui/switch";
import { ResumePaper } from "./resume-paper";

const LEGEND: ReadonlyArray<{ kind: HighlightKind; swatch: string; text: string }> = [
  {
    kind: "moved",
    swatch: "border-l-2 border-sky-600 bg-white",
    text: "Placed in a different position.",
  },
  {
    kind: "rephrased",
    swatch: "bg-amber-100",
    text: "Reworded from a verified item. The other wording is shown underneath.",
  },
  {
    kind: "removed",
    swatch: "bg-rose-50",
    text: "Left out of the tailored version. Shown struck through in the original.",
  },
];

/** Original and tailored previews side by side (stacked below the xl breakpoint). */
export function Comparison({ generation }: { generation: ResumeGeneration }) {
  const [highlight, setHighlight] = useState(true);
  const highlights = useMemo(() => buildHighlights(generation.changes), [generation.changes]);
  const tailored = generation.document;
  const original = generation.original_document;
  const total = highlights.counts.moved + highlights.counts.rephrased + highlights.counts.removed;

  if (!tailored) return null;

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <CardTitle>Compare with the original</CardTitle>
          <CardDescription>
            {generation.decision === "reuse_original"
              ? "The original resume was kept for this job, so both sides match."
              : `${total} highlighted change${total === 1 ? "" : "s"}: ${highlights.counts.moved} moved, ${highlights.counts.rephrased} rephrased, ${highlights.counts.removed} left out.`}
          </CardDescription>
        </div>
        <div className="flex items-center gap-3">
          <span id="highlight-changes-label" className="text-sm font-medium">
            Highlight changes
          </span>
          <Switch
            checked={highlight}
            onCheckedChange={setHighlight}
            aria-labelledby="highlight-changes-label"
            aria-describedby="highlight-legend"
          />
        </div>
      </CardHeader>
      <CardContent className="grid gap-4">
        <ul
          id="highlight-legend"
          aria-label="Highlight legend"
          className="flex flex-wrap gap-x-5 gap-y-2 text-xs"
        >
          {LEGEND.map((entry) => (
            <li key={entry.kind} className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className={`inline-block h-3.5 w-5 rounded-sm ring-1 ring-black/10 ${entry.swatch}`}
              />
              <span>
                <span className="font-medium">{HIGHLIGHT_LABELS[entry.kind]}:</span>{" "}
                <span className="text-muted-foreground">{entry.text}</span>
              </span>
            </li>
          ))}
        </ul>
        <div className="grid gap-6 xl:grid-cols-2">
          {original ? (
            <section aria-labelledby="pane-original" className="grid content-start gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 id="pane-original" className="text-sm font-semibold">
                  Original (master resume)
                </h3>
                {generation.original_layout ? (
                  <Badge>
                    {pageCountLabel(
                      generation.original_layout.page_count,
                      generation.original_layout.page_limit,
                    )}
                  </Badge>
                ) : null}
              </div>
              <ResumePaper
                document={original}
                layout={generation.original_layout}
                label="Original resume preview"
                side="original"
                highlights={highlights.original}
                showHighlights={highlight}
              />
            </section>
          ) : null}
          <section aria-labelledby="pane-tailored" className="grid content-start gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="pane-tailored" className="text-sm font-semibold">
                Tailored for {generation.job ? generation.job.company_name : "this job"}
              </h3>
              {generation.layout ? (
                <Badge tone={generation.layout.fits ? "success" : "warning"}>
                  {pageCountLabel(generation.layout.page_count, generation.layout.page_limit)}
                </Badge>
              ) : null}
            </div>
            <ResumePaper
              document={tailored}
              layout={generation.layout}
              label="Tailored resume preview"
              side="tailored"
              highlights={highlights.tailored}
              showHighlights={highlight}
            />
          </section>
        </div>
      </CardContent>
    </Card>
  );
}
