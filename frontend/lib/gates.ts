// Quality gates for a generated resume: labels, ordering, and the blocking summary. Framework-free.
import type { Tone } from "./format.ts";
import type { GateSeverity, QualityGate, QualityGateKey, QualityReport } from "./types.ts";
import { QUALITY_GATE_KEYS } from "./types.ts";

export const GATE_LABELS: Record<QualityGateKey, string> = {
  factual_accuracy: "Factual accuracy",
  skills_authenticity: "Skills authenticity",
  experience_consistency: "Experience consistency",
  date_consistency: "Date consistency",
  keyword_relevance: "Keyword relevance",
  grammar: "Grammar",
  ats_readability: "ATS readability",
  page_count: "Page count",
  professional_formatting: "Professional formatting",
};

export const SEVERITY_LABELS: Record<GateSeverity, string> = {
  block: "Blocks saving",
  warn: "Warning",
  info: "Info",
};

const SEVERITY_RANK: Record<GateSeverity, number> = { block: 0, warn: 1, info: 2 };

/** The server label, else the known label, else the key made readable. */
export function gateLabel(gate: Pick<QualityGate, "key" | "label">): string {
  if (gate.label.trim()) return gate.label.trim();
  const known = (GATE_LABELS as Record<string, string>)[gate.key];
  if (known) return known;
  const spaced = gate.key.replace(/[_-]+/g, " ").trim();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function severityLabel(severity: string): string {
  return (SEVERITY_LABELS as Record<string, string>)[severity] ?? "Info";
}

function severityRank(severity: string): number {
  return (SEVERITY_RANK as Record<string, number>)[severity] ?? 3;
}

function keyRank(key: string): number {
  const index = (QUALITY_GATE_KEYS as readonly string[]).indexOf(key);
  return index === -1 ? QUALITY_GATE_KEYS.length : index;
}

/** Failed gates first; within that, blocking before warnings before info; then the contract's order. */
export function sortGates(gates: readonly QualityGate[]): QualityGate[] {
  return [...gates].sort(
    (a, b) =>
      Number(a.passed) - Number(b.passed) ||
      severityRank(a.severity) - severityRank(b.severity) ||
      keyRank(a.key) - keyRank(b.key) ||
      a.key.localeCompare(b.key),
  );
}

export function gateTone(gate: Pick<QualityGate, "passed" | "severity">): Tone {
  if (gate.passed) return "success";
  if (gate.severity === "block") return "danger";
  if (gate.severity === "warn") return "warning";
  return "info";
}

export interface GateSummary {
  /** True when the report did not pass (saving is blocked). */
  blocked: boolean;
  blocking: QualityGate[];
  warnings: QualityGate[];
  passedCount: number;
  total: number;
  message: string;
}

/** One-line status for the quality panel and the generation header. */
export function gateSummary(quality: QualityReport): GateSummary {
  const sorted = sortGates(quality.gates);
  const blocking = sorted.filter((g) => !g.passed && g.severity === "block");
  const warnings = sorted.filter((g) => !g.passed && g.severity !== "block");
  const passedCount = sorted.filter((g) => g.passed).length;
  const total = sorted.length;
  const blocked = !quality.passed;
  let message: string;
  if (blocked) {
    message = blocking.length
      ? `Blocked by ${blocking.map(gateLabel).join(", ")}. This resume cannot be saved until these pass.`
      : "Quality checks did not pass. This resume cannot be saved.";
  } else if (warnings.length) {
    message = `${passedCount} of ${total} checks passed. Review ${warnings.length} warning${warnings.length === 1 ? "" : "s"} before using it.`;
  } else {
    message = `All ${total} checks passed.`;
  }
  return { blocked, blocking, warnings, passedCount, total, message };
}
