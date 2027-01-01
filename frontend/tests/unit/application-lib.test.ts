import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  APPLICATION_STATUS_LABELS,
  applicationListQuery,
  applicationPollInterval,
  BOARD_COLUMNS,
  buildAnswers,
  can,
  fromDateInput,
  groupByColumn,
  metricValues,
  parseApplicationFilters,
  serializeApplicationFilters,
  toDateInput,
  updateApplicationFilters,
} from "../../lib/applications.ts";
import { APPLICATION_STATUSES, type ApplicationQuestion } from "../../lib/types.ts";

function question(id: string, sensitive: boolean, text = ""): ApplicationQuestion {
  return {
    id,
    key: id,
    label: id,
    field_type: "text",
    required: false,
    sensitive,
    options: [],
    order: 0,
    answer: {
      text,
      source: "none",
      classification: "requires_user_input",
      requires_confirmation: false,
      confirmed_at: null,
      verified_fact_ids: [],
    },
  };
}

describe("application board and labels", () => {
  it("puts every status in exactly one column and labels it", () => {
    const placed = BOARD_COLUMNS.flatMap((c) => c.statuses);
    assert.deepEqual([...placed].sort(), [...APPLICATION_STATUSES].sort());
    for (const status of APPLICATION_STATUSES) assert.ok(APPLICATION_STATUS_LABELS[status]);
  });

  it("groups unconfirmed under Submitted with its own label", () => {
    const columns = groupByColumn([{ status: "submission_unconfirmed" as const }]);
    assert.equal(columns.find((c) => c.label === "Submitted")?.items.length, 1);
    assert.equal(APPLICATION_STATUS_LABELS.submission_unconfirmed, "Submission unconfirmed");
  });

  it("sums metrics and treats missing counts as zero", () => {
    const values = metricValues({ total: 3, counts: { interview_scheduled: 1, interview_completed: 2 } });
    assert.equal(values.find((v) => v.label === "Interviews")?.value, 3);
    assert.equal(values.find((v) => v.label === "Offers")?.value, 0);
  });
});

describe("application gating and polling", () => {
  it("allows only listed actions", () => {
    assert.ok(can({ allowed_actions: ["approve"] }, "approve"));
    assert.ok(!can({ allowed_actions: ["approve"] }, "delete"));
  });

  it("polls only while preparing", () => {
    assert.equal(applicationPollInterval("preparing"), 2000);
    assert.equal(applicationPollInterval("prepared"), false);
    assert.equal(applicationPollInterval(undefined), false);
  });
});

describe("application filters", () => {
  it("round-trips valid values and drops invalid ones", () => {
    const filters = parseApplicationFilters(
      new URLSearchParams(
        "status=submitted,nope,approved&min_score=70&created_after=2026-01-31&page=2&view=list&q=acme",
      ),
    );
    assert.deepEqual(filters.status, ["submitted", "approved"]);
    assert.deepEqual(
      parseApplicationFilters(new URLSearchParams(serializeApplicationFilters(filters))),
      filters,
    );
    const bad = parseApplicationFilters(new URLSearchParams("min_score=101&created_after=2026-02-31&page=0"));
    assert.equal(bad.min_score, null);
    assert.equal(bad.created_after, "");
    assert.equal(bad.page, 1);
  });

  it("builds the API query and resets the page on a change", () => {
    const filters = parseApplicationFilters(new URLSearchParams("status=approved,submitted&page=3"));
    const query = applicationListQuery(filters);
    assert.equal(query.status, "approved,submitted");
    assert.equal(query.page_size, 100);
    assert.equal(query.q, undefined);
    assert.equal(updateApplicationFilters(filters, { q: "x" }).page, 1);
    assert.equal(updateApplicationFilters(filters, { page: 4 }).page, 4);
  });
});

describe("application answers", () => {
  const questions = [question("plain", false), question("visa", true, "Yes")];

  it("sends nothing when untouched", () => {
    assert.deepEqual(buildAnswers(questions, {}), { answers: [], errors: {} });
  });

  it("requires a tick before saving a sensitive value", () => {
    const result = buildAnswers(questions, { plain: { text: "a" }, visa: { text: "No" } });
    assert.deepEqual(result.answers, [{ question_id: "plain", text: "a", confirm: true }]);
    assert.ok(result.errors.visa);
    assert.deepEqual(buildAnswers(questions, { visa: { confirm: true } }).answers, [
      { question_id: "visa", text: "Yes", confirm: true },
    ]);
    assert.deepEqual(buildAnswers(questions, { visa: { text: "" } }).answers, [
      { question_id: "visa", text: "", confirm: false },
    ]);
  });
});

describe("follow-up date", () => {
  it("round-trips a local date and clears when empty", () => {
    assert.equal(toDateInput(fromDateInput("2026-03-05")), "2026-03-05");
    assert.equal(fromDateInput(""), null);
    assert.equal(toDateInput(null), "");
  });
});
