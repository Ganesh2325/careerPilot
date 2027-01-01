import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ApiError } from "../../lib/api/errors.ts";
import {
  duplicateView,
  endedApprovalTitle,
  isConflict,
  markSubmittedBody,
} from "../../lib/application-integrity.ts";
import type { ApplicationDuplicate, DuplicateLevel } from "../../lib/types.ts";

const duplicate = (level: DuplicateLevel): ApplicationDuplicate => ({
  level,
  message: "Server message",
  matches: [],
});

describe("duplicate check", () => {
  it("titles each level differently and keeps the server's message", () => {
    const titles = (["strong", "possible", "none"] as const).map(
      (level) => duplicateView({ duplicate: duplicate(level), duplicate_warning: null })?.title,
    );
    assert.deepEqual(titles, [
      "Already applied - strong match",
      "Possible duplicate - please review",
      "No known earlier application",
    ]);
  });

  it("claims nothing when the server says nothing", () => {
    assert.equal(duplicateView({ duplicate_warning: null }), null);
  });

  it("falls back to the warning of an older response", () => {
    const view = duplicateView({ duplicate_warning: "Looks like the same job." });
    assert.equal(view?.level, "possible");
    assert.equal(view?.message, "Looks like the same job.");
    assert.deepEqual(view?.matches, []);
  });

  it("prefers the structured level over a leftover warning", () => {
    const view = duplicateView({ duplicate: duplicate("none"), duplicate_warning: "old" });
    assert.equal(view?.level, "none");
  });

  it("asks for a review when the level is unknown", () => {
    const view = duplicateView({
      duplicate: duplicate("certain" as DuplicateLevel),
      duplicate_warning: null,
    });
    assert.equal(view?.level, "possible");
  });
});

describe("mark-submitted body", () => {
  it("sends only what the user provided", () => {
    assert.deepEqual(markSubmittedBody(), {});
    assert.deepEqual(markSubmittedBody("  ", false), {});
    assert.deepEqual(markSubmittedBody(" REF "), { confirmation_reference: "REF" });
    assert.deepEqual(markSubmittedBody(undefined, true), { already_submitted: true });
    assert.deepEqual(markSubmittedBody("REF", true), {
      confirmation_reference: "REF",
      already_submitted: true,
    });
  });
});

describe("ended approval title", () => {
  it("does not blame the documents for a listing problem", () => {
    assert.equal(endedApprovalTitle("The job closed."), "Your approval ended");
    assert.equal(endedApprovalTitle("The posting is older than your limit."), "Your approval ended");
  });

  it("names the documents otherwise", () => {
    for (const reason of ["", "The documents or answers changed."]) {
      assert.equal(endedApprovalTitle(reason), "Documents changed since you approved");
    }
  });
});

describe("concurrent changes", () => {
  it("recognizes only the conflict code", () => {
    assert.equal(isConflict(new ApiError(409, "conflict", "Reload and retry.")), true);
    assert.equal(isConflict(new ApiError(409, "approval_required", "Approve first.")), false);
    assert.equal(isConflict(new Error("conflict")), false);
  });
});
