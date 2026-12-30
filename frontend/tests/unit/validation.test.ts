import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  currencyError,
  emailError,
  endBeforeStart,
  hasErrors,
  httpUrlError,
  parseOptionalInt,
  partialDateError,
  passwordError,
  passwordRules,
  splitList,
} from "../../lib/validation.ts";

describe("password rules (mirror Django validators)", () => {
  it("reports each rule", () => {
    const met = (pw: string) => Object.fromEntries(passwordRules(pw).map((r) => [r.id, r.met]));
    assert.deepEqual(met(""), { length: false, not_numeric: false, not_common: false });
    assert.deepEqual(met("1234567890"), { length: true, not_numeric: false, not_common: false });
    assert.deepEqual(met("Password123"), { length: true, not_numeric: true, not_common: false });
    assert.deepEqual(met("tangerine-otter-42"), { length: true, not_numeric: true, not_common: true });
    assert.deepEqual(met("short"), { length: false, not_numeric: true, not_common: true });
  });

  it("produces one error message", () => {
    assert.equal(passwordError(""), "Enter a password.");
    assert.match(passwordError("short") ?? "", /at least 10 characters/);
    assert.equal(passwordError("tangerine-otter-42"), undefined);
  });
});

describe("field validators", () => {
  it("validates emails", () => {
    assert.equal(emailError("ada@example.com"), undefined);
    assert.equal(emailError(""), "Enter your email address.");
    assert.equal(emailError("ada@"), "Enter a valid email address.");
  });

  it("validates partial dates like the backend regex", () => {
    for (const ok of ["", "2024", "2024-01", "2024-12"]) assert.equal(partialDateError(ok), undefined, ok);
    for (const bad of ["24", "2024-1", "2024-13", "2024-00", "2024/01", "2024-01-05"]) {
      assert.equal(partialDateError(bad), "Use YYYY or YYYY-MM.", bad);
    }
    assert.ok(endBeforeStart("2024-05", "2024-04"));
    assert.ok(!endBeforeStart("2024-05", "2024"));
    assert.ok(!endBeforeStart("", "2020"));
  });

  it("accepts only http(s) URLs", () => {
    assert.equal(httpUrlError("https://example.com/job"), undefined);
    assert.equal(httpUrlError("javascript:alert(1)"), "Use an http or https URL.");
    assert.equal(httpUrlError("example.com"), "Enter a full URL, including https://.");
    assert.equal(httpUrlError("", { required: true }), "Enter a URL.");
    assert.equal(httpUrlError(""), undefined);
  });

  it("checks currencies and integers", () => {
    assert.equal(currencyError("USD"), undefined);
    assert.ok(currencyError("usd"));
    assert.deepEqual(parseOptionalInt("", { min: 1, max: 4, label: "Pages" }), { value: null });
    assert.deepEqual(parseOptionalInt("2", { min: 1, max: 4, label: "Pages" }), { value: 2 });
    assert.equal(
      parseOptionalInt("5", { min: 1, max: 4, label: "Pages" }).error,
      "Pages must be between 1 and 4.",
    );
    assert.equal(
      parseOptionalInt("1.5", { min: 1, max: 4, label: "Pages" }).error,
      "Pages must be a whole number.",
    );
  });

  it("splits lists and detects errors", () => {
    assert.deepEqual(splitList("Go, go,  SQL\nRust,"), ["Go", "SQL", "Rust"]);
    assert.ok(hasErrors({ a: undefined, b: "x" }));
    assert.ok(!hasErrors({ a: undefined }));
  });
});

describe("job helpers", () => {
  it("checks board tokens like the backend regex", async () => {
    const { boardTokenError } = await import("../../lib/validation.ts");
    assert.equal(boardTokenError("acme-inc_2.0"), undefined);
    assert.equal(boardTokenError(""), "Enter the board name.");
    assert.ok(boardTokenError("acme inc"));
    assert.ok(boardTokenError("acme/jobs"));
    assert.ok(boardTokenError("a".repeat(101)));
  });

  it("converts date inputs to ISO datetimes that are never in the future", async () => {
    const { dateInputToIso, todayInputValue } = await import("../../lib/validation.ts");
    const now = new Date("2026-03-10T08:00:00Z");
    assert.equal(dateInputToIso("2026-03-01", now), "2026-03-01T12:00:00.000Z");
    assert.equal(dateInputToIso("2026-03-10", now), now.toISOString());
    assert.equal(dateInputToIso("03/10/2026", now), null);
    assert.match(todayInputValue(now), /^\d{4}-\d{2}-\d{2}$/);
  });
});
