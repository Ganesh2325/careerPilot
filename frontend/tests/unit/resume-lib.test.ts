import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { settingsToForm, validateAgentSettings } from "../../lib/agent-settings.ts";
import { gateLabel, gateSummary, sortGates } from "../../lib/gates.ts";
import {
  acceptBlockReason,
  canExport,
  exportFileName,
  GENERATION_POLL_MS,
  generationListQuery,
  generationPollInterval,
  generationProgressSteps,
  generationProviderLabel,
  isGenerationTerminal,
  isVersionAnalyzing,
  pageCountLabel,
  parsePageLimit,
  parseStudioTab,
  regenerateInput,
  studioHref,
} from "../../lib/generation.ts";
import {
  coverageChangeLabel,
  formatCoverage,
  gapList,
  sortKeywords,
  stuffingStatus,
} from "../../lib/keyword-coverage.ts";
import { reportToText } from "../../lib/report-text.ts";
import {
  activeChanges,
  buildHighlights,
  bulletHighlight,
  changeTargetLabel,
  highlightLabel,
  orderedChanges,
} from "../../lib/resume-diff.ts";
import {
  contactParts,
  documentToText,
  findBullet,
  findItem,
  fontSizeCqw,
  layoutSummary,
  marginPercent,
  pageAspectRatio,
  sectionCounts,
} from "../../lib/resume-document.ts";
import type { AgentSettings, GenerationStatus, QualityGate } from "../../lib/types.ts";
import { report } from "./agent-fixtures.ts";
import { change, coverage, generation, quality, resumeDocument } from "./resume-fixtures.ts";

describe("generation status and polling", () => {
  it("polls every 1.5 s until a terminal status, then stops", () => {
    assert.equal(GENERATION_POLL_MS, 1500);
    assert.equal(generationPollInterval("pending"), 1500);
    assert.equal(generationPollInterval("running"), 1500);
    for (const status of ["completed", "failed", "blocked"] as const) {
      assert.equal(generationPollInterval(status), false, status);
      assert.equal(isGenerationTerminal(status), true);
    }
    assert.equal(isGenerationTerminal(undefined), false);
  });

  it("progress steps follow only the states the server reports", () => {
    const statuses = (s: GenerationStatus) => generationProgressSteps(s).map((step) => step.status);
    assert.deepEqual(statuses("pending"), ["running", "pending", "pending"]);
    assert.deepEqual(statuses("running"), ["completed", "running", "pending"]);
    assert.deepEqual(statuses("completed"), ["completed", "completed", "completed"]);
    assert.deepEqual(statuses("failed"), ["completed", "failed", "skipped"]);
  });

  it("explains why accepting is unavailable", () => {
    assert.equal(acceptBlockReason(generation()), null);
    assert.match(acceptBlockReason(generation({ status: "running" })) ?? "", /ready/);
    assert.match(acceptBlockReason(generation({ status: "failed" })) ?? "", /failed/);
    assert.match(acceptBlockReason(generation({ quality: quality({ passed: false }) })) ?? "", /Quality/);
    assert.match(acceptBlockReason(generation({ status: "blocked" })) ?? "", /Quality/);
    assert.match(acceptBlockReason(generation({ accepted_at: "2026-03-10T13:00:00Z" })) ?? "", /Already/);
    assert.match(acceptBlockReason(generation({ document: null })) ?? "", /no resume/);
  });

  it("allows export only for a finished document", () => {
    assert.equal(canExport(generation()), true);
    assert.equal(
      canExport(generation({ status: "blocked" })),
      true,
      "a blocked resume can still be reviewed",
    );
    assert.equal(canExport(generation({ status: "running" })), false);
    assert.equal(canExport(generation({ status: "failed" })), false);
    assert.equal(canExport(generation({ document: null })), false);
  });

  it("regenerates with the same options, forced, or with overrides", () => {
    assert.deepEqual(regenerateInput(generation()), {
      job_id: "j1",
      page_limit: 2,
      page_size: "A4",
      force: true,
    });
    assert.deepEqual(regenerateInput(generation(), { page_limit: 1, page_size: "LETTER" }), {
      job_id: "j1",
      page_limit: 1,
      page_size: "LETTER",
      force: true,
    });
    assert.equal(regenerateInput(generation({ job: null })), null);
  });

  it("validates page limits 1-4", () => {
    assert.deepEqual(parsePageLimit(""), { value: null });
    assert.deepEqual(parsePageLimit(" 3 "), { value: 3 });
    assert.ok(parsePageLimit("0").error);
    assert.ok(parsePageLimit("5").error);
    assert.ok(parsePageLimit("1.5").error);
  });

  it("labels the provider, with demo mode when nothing was rephrased by AI", () => {
    assert.equal(generationProviderLabel(generation()).label, "Gemini · gemini-2.5-flash");
    const mock = generationProviderLabel(
      generation({ provider: { name: "mock", model: "", is_mock: true } }),
    );
    assert.equal(mock.label, "Demo mode — no AI rephrasing");
    assert.equal(mock.demo, true);
    assert.equal(generationProviderLabel(generation({ rephrasing_source: "none" })).demo, true);
  });

  it("formats page counts against the limit", () => {
    assert.equal(pageCountLabel(1, 2), "1 of 2 pages");
    assert.equal(pageCountLabel(3, 2), "3 pages (limit 2)");
    assert.equal(pageCountLabel(1), "1 page");
    assert.equal(pageCountLabel(null, 2), "—");
  });

  it("never polls tailored versions for analysis", () => {
    assert.equal(isVersionAnalyzing({ kind: "original_upload", extraction_status: "processing" }), true);
    assert.equal(isVersionAnalyzing({ kind: "original_upload", extraction_status: "completed" }), false);
    assert.equal(isVersionAnalyzing({ kind: "tailored", extraction_status: "pending" }), false);
    assert.equal(isVersionAnalyzing(null), false);
  });

  it("parses and builds Resume Studio URLs", () => {
    assert.equal(parseStudioTab("tailored"), "tailored");
    assert.equal(parseStudioTab("master"), "master");
    assert.equal(parseStudioTab("nope"), "uploads");
    assert.equal(parseStudioTab(null), "uploads");
    assert.equal(studioHref("tailored"), "/resumes?tab=tailored");
    assert.equal(studioHref("uploads", { version: "v 1", other: null }), "/resumes?tab=uploads&version=v+1");
  });

  it("turns tailored-tab filters into a list query", () => {
    assert.deepEqual(generationListQuery({ status: "", accepted: "", page: 1 }), { page: 1 });
    assert.deepEqual(generationListQuery({ status: "failed", accepted: "no", page: 3 }), {
      page: 3,
      status: "failed",
      accepted: false,
    });
    assert.deepEqual(generationListQuery({ status: "", accepted: "yes", page: 0 }), {
      page: 1,
      accepted: true,
    });
  });

  it("builds a safe fallback export file name", () => {
    assert.equal(exportFileName("pdf", "Acme Backend Engineer"), "acme-backend-engineer.pdf");
    assert.equal(exportFileName("docx", "../../"), "resume.docx");
    assert.equal(exportFileName("pdf", null), "resume.pdf");
  });
});

describe("resume document", () => {
  it("renders plain text with contact line, sections, bullets and skill lines", () => {
    const text = documentToText(resumeDocument());
    assert.equal(
      text,
      [
        "Ada Lovelace",
        "ada@example.com · +44 20 0000 0000 · London · https://github.com/ada/",
        "",
        "SUMMARY",
        "Backend developer.",
        "",
        "EXPERIENCE",
        "Backend Intern — Acme | 2024 – 2025",
        "- Built Django APIs",
        "- Wrote tests",
        "",
        "PROJECTS",
        "Job tracker",
        "https://example.com/tracker",
        "- Used Postgres",
        "Python, Postgres",
        "",
        "SKILLS",
        "Languages: Python, SQL",
        "",
      ].join("\n"),
    );
  });

  it("leaves out empty contact values and empty sections", () => {
    const doc = resumeDocument({
      contact: { name: null, email: "a@b.co", phone: " ", location: null, links: [] },
      summary: null,
      sections: [{ key: "education", title: "Education", items: [] }],
    });
    assert.deepEqual(contactParts(doc.contact), ["a@b.co"]);
    assert.equal(documentToText(doc), "a@b.co\n");
  });

  it("finds items and bullets by id", () => {
    const doc = resumeDocument();
    assert.equal(findItem(doc, "proj-1")?.section.key, "projects");
    assert.equal(findItem(doc, "proj-1")?.itemIndex, 0);
    assert.equal(findItem(doc, "missing"), null);
    assert.equal(findItem(null, "proj-1"), null);
    const bullet = findBullet(doc, "b2");
    assert.equal(bullet?.item.id, "exp-1");
    assert.equal(bullet?.bulletIndex, 1);
    assert.equal(findBullet(doc, "nope"), null);
  });

  it("counts items, bullets and tags per section", () => {
    assert.deepEqual(sectionCounts(resumeDocument()), [
      { key: "experience", title: "Experience", items: 1, bullets: 2, tags: 0 },
      { key: "projects", title: "Projects", items: 1, bullets: 1, tags: 2 },
      { key: "skills", title: "Skills", items: 1, bullets: 0, tags: 2 },
    ]);
    assert.deepEqual(sectionCounts(null), []);
  });

  it("computes page geometry for A4 and Letter", () => {
    assert.equal(pageAspectRatio("A4"), "8.27 / 11.69");
    assert.equal(pageAspectRatio("LETTER"), "8.5 / 11");
    assert.equal(marginPercent("LETTER", 0.85), 10);
    assert.equal(marginPercent("LETTER", null), marginPercent("LETTER", 0.6), "default margin");
    assert.equal(fontSizeCqw("LETTER", 10.2), 1.667);
    assert.equal(
      layoutSummary({ page_count: 1, page_limit: 2, font_size_pt: 10.5, margin_in: 0.6, fits: true }),
      "1 page of 2 allowed · 10.5 pt text · 0.6 in margins",
    );
  });
});

describe("resume diff highlights", () => {
  it("orders changes by order then id, without mutating the input", () => {
    const input = [change("b", { order: 2 }), change("z", { order: 1 }), change("a", { order: 1 })];
    assert.deepEqual(
      orderedChanges(input).map((c) => c.id),
      ["a", "z", "b"],
    );
    assert.deepEqual(
      input.map((c) => c.id),
      ["b", "z", "a"],
    );
  });

  it("marks moved, removed and rephrased targets in the right panes", () => {
    const h = buildHighlights([
      change("c1", { type: "section_reordered", section: "projects", target_id: null, order: 1 }),
      change("c2", { type: "item_reordered", target_id: "proj-1", order: 2 }),
      change("c3", { type: "item_removed", target_id: "exp-9", order: 3 }),
      change("c4", { type: "bullet_removed", target_id: "b2", order: 4 }),
      change("c5", {
        type: "bullet_rephrased",
        target_id: "b1",
        before: "Built APIs",
        after: "Built Django REST APIs",
        order: 5,
      }),
      change("c6", { type: "bullet_reordered", target_id: "b3", order: 6 }),
      change("c7", { type: "skills_reordered", section: "skills", target_id: null, order: 7 }),
      change("c8", {
        type: "summary_rephrased",
        target_id: null,
        before: "Dev.",
        after: "Backend dev.",
        order: 8,
      }),
    ]);
    assert.deepEqual(h.original.sections.get("projects")?.kinds, ["moved"]);
    assert.deepEqual(h.tailored.sections.get("skills")?.kinds, ["moved"]);
    assert.deepEqual(h.tailored.items.get("proj-1")?.kinds, ["moved"]);
    assert.deepEqual(h.original.items.get("exp-9")?.kinds, ["removed"]);
    assert.equal(h.tailored.items.has("exp-9"), false, "removed items are not in the tailored pane");
    assert.deepEqual(h.original.bullets.get("b2")?.kinds, ["removed"]);
    assert.equal(h.tailored.bullets.has("b2"), false);
    const rephrased = h.tailored.bullets.get("b1");
    assert.deepEqual(rephrased?.kinds, ["rephrased"]);
    assert.equal(rephrased?.before, "Built APIs");
    assert.equal(rephrased?.after, "Built Django REST APIs");
    assert.equal(h.original.bullets.get("b1")?.after, "Built Django REST APIs");
    assert.deepEqual(h.tailored.bullets.get("b3")?.kinds, ["moved"]);
    assert.equal(h.tailored.summary?.after, "Backend dev.");
    assert.deepEqual(h.counts, { moved: 4, removed: 2, rephrased: 2 });
  });

  it("ignores reverted changes and changes without a target", () => {
    const changes = [
      change("c1", { type: "bullet_rephrased", target_id: "b1", reverted: true, before: "x", after: "y" }),
      change("c2", { type: "item_removed", target_id: null }),
    ];
    const h = buildHighlights(changes);
    assert.equal(h.tailored.bullets.size, 0);
    assert.equal(h.original.items.size, 0);
    assert.deepEqual(h.counts, { moved: 0, removed: 0, rephrased: 0 });
    assert.deepEqual(
      activeChanges(changes).map((c) => c.id),
      ["c2"],
    );
  });

  it("merges several changes on one target in a stable kind order", () => {
    const h = buildHighlights([
      change("c2", { type: "bullet_reordered", target_id: "b1", order: 2 }),
      change("c1", { type: "bullet_rephrased", target_id: "b1", before: "old", after: "new", order: 1 }),
    ]);
    const mark = h.tailored.bullets.get("b1");
    assert.deepEqual(mark?.kinds, ["rephrased", "moved"]);
    assert.deepEqual(mark?.changeIds, ["c1", "c2"]);
    assert.equal(mark?.before, "old");
    assert.equal(highlightLabel(mark?.kinds ?? []), "Rephrased and moved");
  });

  it("falls back to the bullet's own source for rephrased wording", () => {
    const pane = buildHighlights([]).tailored;
    const bullet = { id: "b9", text: "New words", source: "rephrased", original_text: "Old words" };
    assert.deepEqual(bulletHighlight(pane, bullet, "tailored"), {
      kinds: ["rephrased"],
      changeIds: [],
      before: "Old words",
      after: "New words",
    });
    assert.equal(bulletHighlight(pane, bullet, "original"), null);
    assert.equal(bulletHighlight(pane, { ...bullet, source: "original" }, "tailored"), null);
  });

  it("describes what a change refers to", () => {
    const docs = { original: resumeDocument(), tailored: resumeDocument() };
    assert.equal(
      changeTargetLabel(change("c", { type: "bullet_removed", target_id: "b2" }), docs),
      "Experience · Backend Intern",
    );
    assert.equal(
      changeTargetLabel(change("c", { type: "item_reordered", target_id: "proj-1" }), docs),
      "Projects · Job tracker",
    );
    assert.equal(
      changeTargetLabel(change("c", { type: "section_reordered", section: "skills", target_id: null }), docs),
      "Skills",
    );
    assert.equal(
      changeTargetLabel(change("c", { type: "summary_rephrased", target_id: null }), docs),
      "Summary",
    );
    assert.equal(
      changeTargetLabel(change("c", { type: "item_removed", target_id: "gone", section: null }), docs),
      null,
    );
  });
});

describe("keyword coverage", () => {
  it("formats fractions as clamped percentages", () => {
    assert.equal(formatCoverage(2 / 3), "67%");
    assert.equal(formatCoverage(0), "0%");
    assert.equal(formatCoverage(1.4), "100%");
    assert.equal(formatCoverage(Number.NaN), "—");
    assert.equal(coverageChangeLabel({ original: 1 / 3, tailored: 2 / 3 }), "33% → 67% (+34 points)");
    assert.equal(coverageChangeLabel({ original: 0.5, tailored: 0.5 }), "50% → 50% (no change)");
  });

  it("sorts required first, then missing, then alphabetically", () => {
    assert.deepEqual(
      sortKeywords(coverage().keywords).map((k) => k.keyword),
      ["AWS", "Django", "Python", "kafka"],
    );
  });

  it("lists gaps once, trimmed, required first", () => {
    assert.deepEqual(gapList(coverage()), ["AWS", "kafka"]);
  });

  it("describes keyword stuffing", () => {
    assert.equal(stuffingStatus({ max_repeats: 2, passed: true }).tone, "success");
    const failed = stuffingStatus({ max_repeats: 7, passed: false });
    assert.equal(failed.tone, "danger");
    assert.match(failed.label, /7 times/);
  });
});

describe("quality gates", () => {
  const gate = (overrides: Partial<QualityGate>): QualityGate => ({
    key: "grammar",
    label: "Grammar",
    passed: true,
    severity: "warn",
    findings: [],
    ...overrides,
  });

  it("orders failed before passed, block before warn before info, then the contract order", () => {
    const gates = [
      gate({ key: "grammar", passed: true }),
      gate({ key: "page_count", passed: false, severity: "info" }),
      gate({ key: "ats_readability", passed: false, severity: "warn" }),
      gate({ key: "skills_authenticity", passed: false, severity: "block" }),
      gate({ key: "factual_accuracy", passed: true, severity: "block" }),
    ];
    assert.deepEqual(
      sortGates(gates).map((g) => g.key),
      ["skills_authenticity", "ats_readability", "page_count", "factual_accuracy", "grammar"],
    );
  });

  it("summarizes blocking gates", () => {
    const blocked = gateSummary({
      passed: false,
      gates: [
        gate({ key: "factual_accuracy", label: "Factual accuracy", passed: false, severity: "block" }),
        gate({ key: "grammar", passed: false, severity: "warn" }),
      ],
    });
    assert.equal(blocked.blocked, true);
    assert.deepEqual(
      blocked.blocking.map((g) => g.key),
      ["factual_accuracy"],
    );
    assert.match(blocked.message, /Blocked by Factual accuracy/);
    const warned = gateSummary(quality());
    assert.equal(warned.blocked, false);
    assert.equal(warned.message, "2 of 3 checks passed. Review 1 warning before using it.");
    assert.equal(gateSummary({ passed: true, gates: [gate({})] }).message, "All 1 checks passed.");
  });

  it("falls back to known or readable labels", () => {
    assert.equal(gateLabel({ key: "ats_readability", label: "" }), "ATS readability");
    assert.equal(gateLabel({ key: "new_gate_key", label: " " }), "New gate key");
    assert.equal(gateLabel({ key: "grammar", label: "Spelling and grammar" }), "Spelling and grammar");
  });
});

describe("tailoring report and settings", () => {
  it("includes prepared resumes in the report text", () => {
    const text = reportToText(
      report({
        documents: [
          {
            job_id: "j1",
            title: "Backend Engineer",
            company_name: "Acme",
            generation_id: "g1",
            decision: "tailored",
            quality_passed: true,
            page_count: 1,
            changes_count: 4,
            gaps: ["Kafka"],
          },
        ],
      }),
      { origin: "https://app.example.com" },
    );
    assert.ok(text.includes("PREPARED RESUMES"));
    assert.ok(text.includes("- Backend Engineer at Acme: Tailored · Quality passed · 1 page · 4 changes"));
    assert.ok(text.includes("  Not in your verified profile (not added): Kafka"));
    assert.ok(text.includes("  Review: https://app.example.com/resumes/tailor/g1"));
    assert.ok(!reportToText(report()).includes("PREPARED RESUMES"), "no section without documents");
  });

  it("validates max_tailored_resumes from 0 to 10", () => {
    const settings: AgentSettings = {
      enabled_agents: ["resume_tailoring"],
      enabled_sources: ["mock"],
      max_jobs_per_run: 50,
      min_match_score: 60,
      max_shortlist: 10,
      max_tailored_resumes: 0,
      llm_explanations_enabled: false,
      daily_token_budget: 0,
      concurrency: 2,
    };
    assert.equal(validateAgentSettings(settingsToForm(settings)).value?.max_tailored_resumes, 0);
    const tooMany = validateAgentSettings({ ...settingsToForm(settings), max_tailored_resumes: "11" });
    assert.equal(tooMany.value, null);
    assert.equal(tooMany.errors.max_tailored_resumes, "Enter a number from 0 to 10.");
  });
});
