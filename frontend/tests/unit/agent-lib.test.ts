import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  activityPollInterval,
  budgetUsage,
  elapsedMs,
  formatDay,
  formatDuration,
  formatPreview,
  formatRate,
  formatTokens,
  formatUsd,
  intentChips,
  laterPhase,
  providerLabel,
  workflowTone,
} from "../../lib/agent-format.ts";
import {
  isAgentToggleable,
  settingsToForm,
  toggleName,
  validateAgentSettings,
  type AgentSettingsForm,
} from "../../lib/agent-settings.ts";
import {
  categoryLabel,
  categoryTone,
  componentScale,
  confidenceLabel,
  explanationSourceLabel,
  fitLabel,
  formatScore,
  normalizeScore,
  scoreTone,
  toPercent,
} from "../../lib/match.ts";
import {
  characterCount,
  checkMessage,
  contextProfile,
  currentWorkflowId,
  EXAMPLE_PROMPTS,
  shouldSubmitOnKey,
  workflowCardMessageIds,
} from "../../lib/assistant.ts";
import { reportFileName, reportToText } from "../../lib/report-text.ts";
import { emptySearchProfile } from "../../lib/search-profile.ts";
import type { AgentSettings, ChatMessage, SearchIntent, SearchProfile } from "../../lib/types.ts";
import { report } from "./agent-fixtures.ts";

describe("match formatting", () => {
  it("labels and colors categories, with a neutral fallback", () => {
    assert.equal(categoryLabel("strong"), "Strong match");
    assert.equal(categoryLabel("eligibility_unclear", true), "Eligibility unclear");
    assert.equal(categoryLabel("amazing"), "Not categorized");
    assert.equal(categoryTone("poor"), "danger");
    assert.equal(categoryTone("amazing"), "neutral");
  });

  it("formats and clamps scores without inventing them", () => {
    assert.equal(formatScore(86), "86/100");
    assert.equal(formatScore(86.6), "87/100");
    assert.equal(formatScore(140), "100/100");
    assert.equal(formatScore(null), "—");
    assert.equal(formatScore(Number.NaN), "—");
    assert.equal(normalizeScore(-3), 0);
    assert.deepEqual([90, 65, 45, 10, null].map(scoreTone), [
      "success",
      "info",
      "warning",
      "danger",
      "neutral",
    ]);
  });

  it("decides the unit of component weights and scores per report", () => {
    assert.equal(componentScale([0.3, 0.5, 0.2]), 1);
    assert.equal(componentScale([30, 50, 1]), 100);
    assert.equal(componentScale([]), 100);
    assert.equal(toPercent(0.25, 1), 25);
    assert.equal(toPercent(72, 100), 72);
    assert.equal(toPercent(250, 100), 100);
  });

  it("labels sources, confidence and fit", () => {
    assert.equal(explanationSourceLabel("llm"), "AI explanation");
    assert.equal(explanationSourceLabel("deterministic"), "Rule-based explanation");
    assert.equal(confidenceLabel("low"), "Low confidence");
    assert.equal(confidenceLabel("??"), "Confidence unknown");
    assert.deepEqual(fitLabel(null), { label: "Unknown", tone: "neutral" });
    assert.deepEqual(fitLabel(false), { label: "Does not fit", tone: "danger" });
  });
});

describe("agent formatting", () => {
  it("formats durations, tokens, money and rates", () => {
    assert.equal(formatDuration(850), "850 ms");
    assert.equal(formatDuration(4200), "4.2 s");
    assert.equal(formatDuration(42_000), "42 s");
    assert.equal(formatDuration(185_000), "3 min 05 s");
    assert.equal(formatDuration(3_720_000), "1 h 02 min");
    assert.equal(formatDuration(null), "—");
    assert.equal(formatTokens(12345), "12,345");
    assert.equal(formatUsd("0.0012"), "$0.0012");
    assert.equal(formatUsd("1.5"), "$1.50");
    assert.equal(formatUsd("0"), "$0.00");
    assert.equal(formatUsd("abc"), "—");
    assert.equal(formatRate(0.934), "93%");
    assert.equal(formatRate(null), "No runs");
    assert.equal(elapsedMs("2026-01-01T00:00:00Z", "2026-01-01T00:00:05Z"), 5000);
    assert.equal(elapsedMs(null, null), null);
    assert.equal(formatDay("2026-03-01"), "Mar 1");
    assert.equal(formatDay("not a date"), "not a date");
  });

  it("labels the provider, including demo mode", () => {
    assert.deepEqual(providerLabel({ name: "gemini", model: "gemini-2.5-flash", is_mock: false }), {
      label: "Gemini · gemini-2.5-flash",
      tone: "info",
    });
    assert.equal(
      providerLabel({ name: "mock", model: "mock-1", is_mock: true }).label,
      "Demo mode — mock AI",
    );
    assert.equal(workflowTone("completed_with_errors"), "warning");
  });

  it("builds intent chips and omits empty groups", () => {
    const intent: SearchIntent = {
      roles: ["AI Engineer"],
      alternative_roles: ["ML Engineer"],
      locations: ["Bengaluru", "Remote India"],
      work_modes: ["remote", "hybrid"],
      experience_levels: [],
      max_years_experience: 2,
      freshness_days: 7,
      target_count: null,
      company_include: [],
      company_exclude: [],
      skip_applied: true,
      required_skills: ["Python"],
      preferred_skills: [],
      outcomes: [],
      notes: null,
    };
    assert.deepEqual(intentChips(intent), [
      { group: "Roles", values: ["AI Engineer", "ML Engineer"] },
      { group: "Locations", values: ["Bengaluru", "Remote India"] },
      { group: "Work modes", values: ["Remote", "Hybrid"] },
      { group: "Max experience", values: ["Up to 2 years"] },
      { group: "Freshness", values: ["Posted in the last 7 days"] },
      { group: "Required skills", values: ["Python"] },
    ]);
    assert.deepEqual(intentChips(null), []);
  });

  it("limits output previews", () => {
    assert.deepEqual(formatPreview({ a: 1 }), { text: '{\n  "a": 1\n}', truncated: false });
    const big = formatPreview({ text: "x".repeat(100) }, 20);
    assert.equal(big.truncated, true);
    assert.equal(big.text.length, 22);
  });

  it("compares today's tokens to the budget", () => {
    assert.deepEqual(budgetUsage(2500, 10_000), { percent: 25, over: false, remaining: 7500 });
    assert.deepEqual(budgetUsage(12_000, 10_000), { percent: 100, over: true, remaining: 0 });
    assert.deepEqual(budgetUsage(100, 0), { percent: null, over: false, remaining: null });
  });

  it("polls activity faster while workflows run and not at all while hidden", () => {
    assert.equal(activityPollInterval(1, true), 3000);
    assert.equal(activityPollInterval(0, true), 30_000);
    assert.equal(activityPollInterval(3, false), false);
  });

  it("finds the phase for skipped later stages", () => {
    assert.equal(laterPhase([{ available_in_phase: 5 }, { available_in_phase: 4 }]), 4);
    assert.equal(laterPhase([]), 5, "defaults to the phase after the current one (4)");
    assert.equal(laterPhase(null), 5);
  });
});

describe("agent settings form", () => {
  const settings: AgentSettings = {
    enabled_agents: ["job_search_agent", "matching_agent"],
    enabled_sources: ["mock", "greenhouse"],
    max_jobs_per_run: 50,
    min_match_score: 60,
    max_shortlist: 10,
    max_tailored_resumes: 3,
    llm_explanations_enabled: true,
    daily_token_budget: 200_000,
    concurrency: 4,
  };

  it("round-trips valid settings", () => {
    const result = validateAgentSettings(settingsToForm(settings));
    assert.deepEqual(result.value, settings);
    assert.equal(Object.values(result.errors).filter(Boolean).length, 0);
  });

  it("enforces the contract ranges and whole numbers", () => {
    const form: AgentSettingsForm = {
      ...settingsToForm(settings),
      max_jobs_per_run: "201",
      min_match_score: "-1",
      max_shortlist: "0",
      concurrency: "2.5",
      daily_token_budget: "",
    };
    const result = validateAgentSettings(form);
    assert.equal(result.value, null);
    assert.equal(result.errors.max_jobs_per_run, "Enter a number from 1 to 200.");
    assert.equal(result.errors.min_match_score, "Enter a whole number.");
    assert.equal(result.errors.max_shortlist, "Enter a number from 1 to 50.");
    assert.equal(result.errors.concurrency, "Enter a whole number.");
    assert.equal(result.errors.daily_token_budget, "Enter a number.");
    const edges = validateAgentSettings({
      ...settingsToForm(settings),
      max_jobs_per_run: "200",
      min_match_score: "0",
      max_shortlist: "50",
      concurrency: "8",
      daily_token_budget: "0",
    });
    assert.ok(edges.value);
    assert.equal(
      validateAgentSettings({ ...settingsToForm(settings), concurrency: "9" }).errors.concurrency,
      "Enter a number from 1 to 8.",
    );
  });

  it("drops unknown agents and sources and de-duplicates", () => {
    const result = validateAgentSettings(
      {
        ...settingsToForm(settings),
        enabled_agents: ["matching_agent", "gone", "matching_agent"],
        enabled_sources: ["mock", "old"],
      },
      { agents: ["matching_agent", "job_search_agent"], sources: ["mock"] },
    );
    assert.deepEqual(result.value?.enabled_agents, ["matching_agent"]);
    assert.deepEqual(result.value?.enabled_sources, ["mock"]);
  });

  it("only lets enabled agents up to Phase 4 be switched", () => {
    assert.equal(isAgentToggleable({ phase: 3, enabled: true }), true);
    assert.equal(isAgentToggleable({ phase: 4, enabled: true }), true, "resume_tailoring is phase 4");
    assert.equal(isAgentToggleable({ phase: 5, enabled: true }), false);
    assert.equal(isAgentToggleable({ phase: 4, enabled: false }), false);
    assert.deepEqual(toggleName(["a", "b"], "a", false), ["b"]);
    assert.deepEqual(toggleName(["b"], "a", true), ["b", "a"]);
    assert.deepEqual(toggleName(["a"], "a", true), ["a"]);
  });
});

describe("report as text", () => {
  it("includes every populated section with plain values", () => {
    const text = reportToText(report(), {
      workflow: { title: "Backend", status: "completed", user_message: "Find backend jobs" },
      origin: "https://app.example.com",
    });
    for (const expected of [
      "12 relevant backend roles\n",
      "Request: Find backend jobs",
      "Status: Completed",
      "OVERVIEW\n--------\nWe searched 2 sources.\n\nThree jobs are strong matches.",
      "Roles: Backend Developer",
      "Sources searched: 2 (1 failed)",
      "1. Backend Engineer at Acme (Pune, India)",
      "   Score 86/100 · Strong match · High confidence",
      "   Missing required skills: Kafka",
      "   AI explanation: Strong overlap with your verified Django work.",
      "   Apply: https://jobs.example.com/1",
      "   Details: https://app.example.com/jobs/j1",
      "- SRE at Beta: 41/100 (Partial match) — Ops heavy",
      "- Staff Engineer at Gamma: Needs 10+ years",
      "- Kafka: required by 4 jobs",
      "- Lever: failed, fetched 0, new 0 — error: Timed out",
      "- [pass] No invented skills: All skills cited",
      "- Tailored resumes (available in Phase 4)",
      "- Review shortlisted jobs: https://app.example.com/jobs?ordering=-match_score",
      "AI usage: 1,200 in · 300 out · $0.0012",
    ]) {
      assert.ok(text.includes(expected), `missing: ${expected}`);
    }
    assert.ok(!text.includes("WARNING"));
  });

  it("warns when QA failed and leaves out empty sections", () => {
    const text = reportToText(
      report({
        qa: { passed: false, checks: [{ name: "Scores in range", passed: false, detail: "" }] },
        top_matches: [],
        recommendations: [],
        limitations: [],
      }),
    );
    assert.ok(text.includes("WARNING: Quality checks did not pass."));
    assert.ok(text.includes("- [FAIL] Scores in range"));
    assert.ok(!text.includes("TOP MATCHES"));
    assert.ok(!text.includes("RECOMMENDATIONS"));
    assert.ok(
      text.includes("Review shortlisted jobs: /jobs?ordering=-match_score"),
      "relative without origin",
    );
  });

  it("names the JSON download safely", () => {
    assert.equal(reportFileName("3f2a9c1e-aaaa-bbbb"), "careerpilot-report-3f2a9c1e.json");
    assert.equal(reportFileName("../../"), "careerpilot-report-workflow.json");
  });
});

describe("assistant composer", () => {
  const msg = (id: string, workflow_id: string | null): ChatMessage => ({
    id,
    role: "assistant",
    content: "",
    workflow_id,
    created_at: "2026-03-10T12:00:00Z",
  });

  it("validates the 1-4000 character message", () => {
    assert.deepEqual(checkMessage("  hi  "), { message: "hi", error: null });
    assert.equal(checkMessage("   ").error, "Type a message first.");
    assert.equal(checkMessage("x".repeat(4000)).error, null);
    assert.equal(checkMessage("x".repeat(4001)).error, "Keep it under 4,000 characters.");
    assert.deepEqual(characterCount("x".repeat(4001)), { label: "4,001 / 4,000", over: true, remaining: -1 });
  });

  it("sends on Enter but not on Shift+Enter or during IME composition", () => {
    assert.equal(shouldSubmitOnKey({ key: "Enter", shiftKey: false }), true);
    assert.equal(shouldSubmitOnKey({ key: "Enter", shiftKey: true }), false);
    assert.equal(shouldSubmitOnKey({ key: "Enter", shiftKey: false, isComposing: true }), false);
    assert.equal(shouldSubmitOnKey({ key: "a", shiftKey: false }), false);
  });

  it("offers the two product-spec example prompts", () => {
    assert.equal(EXAMPLE_PROMPTS.length, 2);
    assert.ok(
      EXAMPLE_PROMPTS[0]?.text.startsWith(
        "Find 30 relevant Full Stack Developer and Backend Developer opportunities in India",
      ),
    );
    assert.ok(
      EXAMPLE_PROMPTS[1]?.text.startsWith(
        "Search for AI Engineer positions in Bengaluru, Hyderabad, Pune, and remote India",
      ),
    );
    for (const p of EXAMPLE_PROMPTS) assert.equal(checkMessage(p.text).error, null);
  });

  it("shows one workflow card per workflow and tracks the current workflow", () => {
    const messages = [msg("m1", null), msg("m2", "w1"), msg("m3", "w1"), msg("m4", "w2"), msg("m5", null)];
    assert.deepEqual([...workflowCardMessageIds(messages)], ["m2", "m4"]);
    assert.equal(currentWorkflowId(messages), "w2");
    assert.equal(currentWorkflowId([msg("m1", null)]), null);
  });

  it("picks the default search profile, else the first active one", () => {
    const base = emptySearchProfile();
    const p = (id: string, is_default: boolean, is_active: boolean): SearchProfile => ({
      ...base,
      id,
      name: id,
      is_default,
      is_active,
      created_at: "",
      updated_at: "",
    });
    assert.equal(contextProfile([p("a", false, true), p("b", true, true)])?.id, "b");
    assert.equal(contextProfile([p("a", false, false), p("c", false, true)])?.id, "c");
    assert.equal(contextProfile([]), null);
  });
});
