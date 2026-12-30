import Link from "next/link";

import { formatDate } from "@/lib/format";
import {
  decisionLabel,
  decisionTone,
  GENERATION_STATUS_LABELS,
  generationProviderLabel,
  generationTone,
  isGenerationTerminal,
  pageCountLabel,
  qualityLabel,
} from "@/lib/generation";
import type {
  GenerationStatus,
  ResumeGeneration,
  ResumeGenerationSummary,
  TailorDecision,
} from "@/lib/types";

import { Badge } from "../ui/badge";
import { Icon } from "../ui/icons";
import { Spinner } from "../ui/spinner";

export function DecisionBadge({ decision }: { decision: TailorDecision | null }) {
  if (!decision) return null;
  return <Badge tone={decisionTone(decision)}>{decisionLabel(decision)}</Badge>;
}

export function QualityBadge({ passed }: { passed: boolean | null }) {
  const { label, tone } = qualityLabel(passed);
  return (
    <Badge tone={tone}>
      <Icon name={passed ? "check" : passed === false ? "alert" : "info"} className="h-3 w-3" />
      {label}
    </Badge>
  );
}

export function GenerationStatusBadge({ status }: { status: GenerationStatus }) {
  const busy = !isGenerationTerminal(status);
  return (
    <Badge tone={generationTone(status)}>
      {busy ? <Spinner size="sm" label="" /> : null}
      {GENERATION_STATUS_LABELS[status] ?? status}
    </Badge>
  );
}

export function GenerationProviderBadge({
  generation,
}: {
  generation: Pick<ResumeGeneration, "provider" | "rephrasing_source">;
}) {
  const { label, tone, demo } = generationProviderLabel(generation);
  return (
    <Badge tone={tone}>
      {demo ? null : <Icon name="sparkle" className="h-3 w-3" />}
      {label}
    </Badge>
  );
}

/** Generation rows linking to /resumes/tailor/{id}. Used by the Tailored tab and the job detail panel. */
export function GenerationList({
  items,
  showJob = true,
  label,
}: {
  items: readonly ResumeGenerationSummary[];
  showJob?: boolean;
  label: string;
}) {
  return (
    <ul className="grid gap-2" aria-label={label}>
      {items.map((g) => {
        const jobLabel = g.job ? `${g.job.title} · ${g.job.company_name}` : "Job no longer available";
        return (
          <li key={g.id}>
            <Link
              href={`/resumes/tailor/${encodeURIComponent(g.id)}`}
              className="grid gap-2 rounded-lg border border-border p-3 hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center"
            >
              <span className="grid min-w-0 gap-1.5">
                <span className="truncate text-sm font-medium">
                  {showJob ? jobLabel : `Generated ${formatDate(g.created_at)}`}
                </span>
                <span className="flex flex-wrap items-center gap-1.5">
                  {g.status !== "completed" ? <GenerationStatusBadge status={g.status} /> : null}
                  <DecisionBadge decision={g.decision} />
                  {isGenerationTerminal(g.status) ? <QualityBadge passed={g.quality_passed} /> : null}
                  {g.accepted_at ? (
                    <Badge tone="success">
                      <Icon name="check" className="h-3 w-3" /> Saved as version
                    </Badge>
                  ) : null}
                </span>
              </span>
              <span className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground sm:justify-end">
                <span>{pageCountLabel(g.page_count)}</span>
                <span>
                  {g.changes_count} change{g.changes_count === 1 ? "" : "s"}
                </span>
                {showJob ? <time dateTime={g.created_at}>{formatDate(g.created_at)}</time> : null}
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
