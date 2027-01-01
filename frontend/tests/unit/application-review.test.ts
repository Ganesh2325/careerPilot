import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  approvalState,
  approvalSummary,
  approvalView,
  checkArea,
  checksFor,
  latestDocument,
  letterParagraphs,
  listingView,
  preparationProblem,
  timeRemaining,
} from "../../lib/application-review.ts";
import type {
  ApplicationApproval,
  ApplicationCheck,
  ApplicationDocument,
  ApplicationListing,
  ApplicationQuestion,
} from "../../lib/types.ts";

const check = (key: string, document?: ApplicationCheck["document"]): ApplicationCheck => ({
  key,
  label: key,
  passed: true,
  severity: "block",
  findings: [],
  ...(document ? { document } : {}),
});

const approval = (over: Partial<ApplicationApproval>): ApplicationApproval => ({
  id: "a1",
  status: "active",
  approved_at: "2026-01-01T00:00:00Z",
  expires_at: "2026-01-08T00:00:00Z",
  revoked_at: null,
  document_versions: [],
  ...over,
});

const doc = (type: ApplicationDocument["type"], version: number): ApplicationDocument => ({
  id: `${type}${version}`,
  type,
  version,
  status: "draft",
  checksum: "x",
  resume_version_id: null,
  generation_id: null,
  created_at: "2026-01-01T00:00:00Z",
  approved_at: null,
});

const question = (id: string, order: number, text: string, field_type: ApplicationQuestion["field_type"]) =>
  ({ id, key: id, label: id, order, field_type, answer: { text } }) as ApplicationQuestion;

describe("quality checks by document", () => {
  const quality = {
    passed: true,
    blocking_findings: [],
    warnings: [],
    validated_at: "2026-01-01T00:00:00Z",
    checks: [check("r", "resume"), check("c", "cover_letter"), check("j", "job"), check("old")],
  };

  it("falls back to the check key when the server sends no document", () => {
    assert.equal(checkArea(check("cover_letter")), "cover_letter");
    assert.equal(checkArea(check("sensitive_confirmed")), "answers");
    assert.equal(checkArea(check("job_open")), "general");
    assert.equal(checkArea(check("resume", "job")), "general");
  });

  it("puts each check beside its document and keeps the rest general", () => {
    assert.deepEqual(
      checksFor({ quality }, "resume").map((c) => c.key),
      ["r"],
    );
    assert.deepEqual(
      checksFor({ quality }, "cover_letter").map((c) => c.key),
      ["c"],
    );
    assert.deepEqual(
      checksFor({ quality }, "general").map((c) => c.key),
      ["j", "old"],
    );
    assert.equal(checkArea(check("x", "application")), "general");
    assert.deepEqual(checksFor({ quality: null }, "resume"), []);
  });
});

describe("approval", () => {
  const now = Date.parse("2026-01-01T00:00:00Z");

  it("formats the time remaining", () => {
    assert.equal(timeRemaining("2026-01-07T23:00:00Z", now), "6 days 23 hours");
    assert.equal(timeRemaining("2026-01-02T00:00:00Z", now), "1 day");
    assert.equal(timeRemaining("2026-01-01T03:05:00Z", now), "3 hours 5 minutes");
    assert.equal(timeRemaining("2026-01-01T00:00:30Z", now), "less than a minute");
    assert.equal(timeRemaining("2025-12-31T00:00:00Z", now), null);
    assert.equal(timeRemaining(null, now), null);
    assert.equal(timeRemaining("not a date", now), null);
  });

  it("derives the state from approval records when the server sends none", () => {
    assert.equal(approvalState({ approvals: [] }).status, "none");
    const older = approval({ id: "a0", status: "revoked", approved_at: "2025-12-01T00:00:00Z" });
    assert.equal(approvalState({ approvals: [older, approval({ status: "expired" })] }).status, "expired");
    assert.equal(approvalState({ approvals: [approval({}), older] }).status, "active");
  });

  it("prefers approval_state and flags changed documents", () => {
    const view = approvalView(
      {
        approvals: [approval({})],
        approval_state: { status: "invalidated", approved_at: null, expires_at: null, reason: "Edited." },
      },
      now,
    );
    assert.equal(view.changed, true);
    assert.equal(view.remaining, null);
    assert.equal(view.reason, "Edited.");
  });

  it("shows an active approval past its expiry as expired", () => {
    const application = { approvals: [approval({})] };
    assert.equal(approvalView(application, now).status, "active");
    assert.equal(approvalView(application, now).remaining, "7 days");
    assert.equal(approvalView(application, Date.parse("2026-02-01T00:00:00Z")).status, "expired");
  });

  it("summarizes the resume, letter, and every answer in order", () => {
    const summary = approvalSummary({
      application_url: "",
      resume: { version_id: "v", generation_id: null, filename: "cv.pdf" },
      documents: [doc("resume", 1), doc("resume", 2), doc("cover_letter", 5)],
      cover_letter: null,
      questions: [
        question("b", 2, "", "text"),
        question("a", 1, "Yes", "radio"),
        question("f", 3, "", "file"),
      ],
    });
    assert.equal(summary.resume, "cv.pdf, version 2");
    assert.equal(summary.coverLetter, "None");
    assert.equal(summary.applicationUrl, "None");
    assert.deepEqual(
      summary.answers.map((a) => [a.id, a.text, a.answered]),
      [
        ["a", "Yes", true],
        ["b", "No answer", false],
        ["f", "Attach on the employer site", false],
      ],
    );
    assert.equal(latestDocument([], "resume"), null);
  });
});

describe("listing and preparation", () => {
  const listing: ApplicationListing = {
    state: "unavailable",
    job_id: null,
    last_verified_at: null,
    posted_at: null,
    message: "Removed.",
    candidates: [],
  };

  it("never calls a missing or unknown listing open", () => {
    assert.equal(listingView(undefined), null);
    assert.equal(listingView(listing)?.title, "Listing is no longer available");
    const unknown = { ...listing, state: "archived" as ApplicationListing["state"] };
    assert.equal(listingView(unknown)?.title, "Listing is no longer available");
    assert.equal(listingView({ ...listing, state: "open" })?.tone, "success");
  });

  it("reports a stale or failed preparation only", () => {
    assert.equal(preparationProblem({}), null);
    assert.equal(preparationProblem({ preparation: { stale: false, attempts: 1, last_error: "" } }), null);
    assert.match(
      preparationProblem({ preparation: { stale: true, attempts: 2, last_error: "" } })?.title ?? "",
      /stopped/,
    );
    assert.equal(
      preparationProblem({ preparation: { stale: false, attempts: 1, last_error: "No resume." } })?.message,
      "No resume.",
    );
  });
});

describe("letterParagraphs", () => {
  it("splits on blank lines and keeps single line breaks", () => {
    assert.deepEqual(letterParagraphs("Dear team,\r\n\r\nLine one\nLine two\n  \n\nRegards\n"), [
      "Dear team,",
      "Line one\nLine two",
      "Regards",
    ]);
    assert.deepEqual(letterParagraphs("  "), []);
  });
});
