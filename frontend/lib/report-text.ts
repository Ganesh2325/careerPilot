// Plain-text rendering of a workflow report for "Copy report as text". Only values from the
// report are used; sections with no data are left out.
import { costSummary, WORKFLOW_STATUS_LABELS } from "./agent-format.ts";
import { decisionLabel, pageCountLabel, qualityLabel } from "./generation.ts";
import {
  categoryLabel,
  confidenceLabel,
  explanationSourceLabel,
  formatScore,
  narrativeSourceLabel,
} from "./match.ts";
import type { WorkflowReport, WorkflowSummary } from "./types.ts";

function section(title: string, lines: string[]): string[] {
  if (lines.length === 0) return [];
  return ["", title.toUpperCase(), "-".repeat(title.length), ...lines];
}

function bullets(items: readonly string[], indent = ""): string[] {
  return items.filter((i) => i.trim()).map((i) => `${indent}- ${i.trim()}`);
}

function joined(label: string, values: readonly string[]): string[] {
  return values.length ? [`${label}: ${values.join(", ")}`] : [];
}

/** Absolute URL for an in-app path, so copied links still work outside the app. */
function absolute(href: string, origin: string | undefined): string {
  if (!origin || !href.startsWith("/") || href.startsWith("//")) return href;
  return `${origin.replace(/\/+$/, "")}${href}`;
}

export function reportToText(
  report: WorkflowReport,
  options: { workflow?: Pick<WorkflowSummary, "title" | "status" | "user_message">; origin?: string } = {},
): string {
  const { workflow, origin } = options;
  const out: string[] = [report.headline.trim() || "Job search report"];
  if (workflow) {
    out.push(`Request: ${workflow.user_message.trim()}`);
    out.push(`Status: ${WORKFLOW_STATUS_LABELS[workflow.status] ?? workflow.status}`);
  }
  out.push(`Generated: ${report.generated_at}`);
  out.push(`Summary source: ${narrativeSourceLabel(report.narrative_source)}`);

  if (!report.qa.passed) {
    out.push("", "WARNING: Quality checks did not pass. Review these results before acting on them.");
  }

  out.push(...section("Overview", report.overview.trim() ? [report.overview.trim()] : []));

  const i = report.interpretation;
  out.push(
    ...section("How the request was understood", [
      ...joined("Roles", i.roles),
      ...joined("Locations", i.locations),
      ...joined("Work modes", i.work_modes),
      ...(i.experience ? [`Experience: ${i.experience}`] : []),
      ...(i.freshness_days ? [`Posted within: ${i.freshness_days} days`] : []),
      ...(i.target_count ? [`Target: ${i.target_count} jobs`] : []),
      ...joined("Skills", i.skills),
      ...(i.notes ? [`Notes: ${i.notes}`] : []),
    ]),
  );

  const s = report.stats;
  out.push(
    ...section("Numbers", [
      `Sources searched: ${s.sources_searched} (${s.sources_failed} failed)`,
      `Jobs fetched: ${s.jobs_fetched}, new: ${s.new_jobs}`,
      `Duplicates removed: ${s.duplicates_removed}`,
      `Filtered out: ${s.filtered_out}`,
      `Evaluated: ${s.evaluated}`,
      `Shortlisted: ${s.shortlisted}`,
    ]),
  );

  out.push(
    ...section(
      "Top matches",
      report.top_matches.flatMap((m, index) => [
        `${index + 1}. ${m.title} at ${m.company_name}${m.location_text ? ` (${m.location_text})` : ""}`,
        `   Score ${formatScore(m.score)} · ${categoryLabel(m.category)} · ${confidenceLabel(m.confidence)}`,
        ...(m.matched_skills.length ? [`   Matched skills: ${m.matched_skills.join(", ")}`] : []),
        ...(m.missing_required_skills.length
          ? [`   Missing required skills: ${m.missing_required_skills.join(", ")}`]
          : []),
        ...(m.reasons_for.length ? ["   Why it fits:", ...bullets(m.reasons_for, "   ")] : []),
        ...(m.reasons_against.length ? ["   Concerns:", ...bullets(m.reasons_against, "   ")] : []),
        ...(m.explanation.trim()
          ? [`   ${explanationSourceLabel(m.explanation_source)}: ${m.explanation.trim()}`]
          : []),
        ...(m.apply_url ? [`   Apply: ${m.apply_url}`] : []),
        `   Details: ${absolute(`/jobs/${encodeURIComponent(m.job_id)}`, origin)}`,
      ]),
    ),
  );

  out.push(
    ...section(
      "Prepared resumes",
      (report.documents ?? []).flatMap((d) => [
        `- ${d.title} at ${d.company_name}: ${decisionLabel(d.decision)} · ${qualityLabel(d.quality_passed).label} · ${pageCountLabel(d.page_count)} · ${d.changes_count} change${d.changes_count === 1 ? "" : "s"}`,
        ...(d.gaps.length ? [`  Not in your verified profile (not added): ${d.gaps.join(", ")}`] : []),
        `  Review: ${absolute(`/resumes/tailor/${encodeURIComponent(d.generation_id)}`, origin)}`,
      ]),
    ),
  );

  out.push(
    ...section(
      "Other evaluated jobs",
      report.other_evaluated.map(
        (o) =>
          `- ${o.title} at ${o.company_name}: ${formatScore(o.score)} (${categoryLabel(o.category)})${o.primary_reason ? ` — ${o.primary_reason}` : ""}`,
      ),
    ),
  );
  out.push(
    ...section(
      "Filtered out",
      report.filtered_out.map((f) => `- ${f.title} at ${f.company_name}: ${f.reason}`),
    ),
  );
  out.push(
    ...section(
      "Skill gaps",
      report.skill_gaps.map(
        (g) => `- ${g.skill}: required by ${g.jobs_requiring} job${g.jobs_requiring === 1 ? "" : "s"}`,
      ),
    ),
  );
  out.push(
    ...section(
      "Sources",
      report.sources.map(
        (src) =>
          `- ${src.name}: ${src.status}, fetched ${src.fetched}, new ${src.new}${src.error_message ? ` — error: ${src.error_message}` : ""}`,
      ),
    ),
  );
  out.push(
    ...section(
      "Quality checks",
      report.qa.checks.map(
        (c) => `- [${c.passed ? "pass" : "FAIL"}] ${c.name}${c.detail ? `: ${c.detail}` : ""}`,
      ),
    ),
  );
  out.push(...section("Recommendations", bullets(report.recommendations)));
  out.push(...section("Limitations", bullets(report.limitations)));
  out.push(
    ...section(
      "Not done in this phase",
      report.skipped_outcomes.map((o) => `- ${o.outcome} (available in Phase ${o.available_in_phase})`),
    ),
  );
  out.push(
    ...section(
      "Next steps",
      report.next_steps.map((n) => `- ${n.title}: ${absolute(n.href, origin)}`),
    ),
  );
  out.push("", `AI usage: ${costSummary(report.cost)}`);
  return `${out.join("\n")}\n`;
}

/** File name for "Download JSON": careerpilot-report-<first 8 of id>.json */
export function reportFileName(workflowId: string): string {
  const short = workflowId.replace(/[^a-zA-Z0-9-]/g, "").slice(0, 8) || "workflow";
  return `careerpilot-report-${short}.json`;
}
