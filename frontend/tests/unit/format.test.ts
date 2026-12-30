import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  experienceLabel,
  formatBytes,
  formatSalary,
  freshnessBadge,
  humanize,
  isExtractionTerminal,
  isSearchRunTerminal,
  numberedLines,
  postedLabel,
  relativeDay,
  relativeTime,
  verifiedLabel,
} from "../../lib/format.ts";

const NOW = new Date("2026-03-10T12:00:00Z");
const daysAgo = (n: number) => new Date(NOW.getTime() - n * 86_400_000).toISOString();

describe("dates", () => {
  it("formats relative days", () => {
    assert.equal(relativeDay(daysAgo(0), NOW), "today");
    assert.equal(relativeDay(daysAgo(1), NOW), "yesterday");
    assert.equal(relativeDay(daysAgo(3), NOW), "3 days ago");
    assert.equal(relativeDay(daysAgo(65), NOW), "2 months ago");
    assert.equal(relativeDay(daysAgo(800), NOW), "2 years ago");
    assert.equal(relativeDay(null, NOW), null);
    assert.equal(relativeDay("not a date", NOW), null);
  });

  it("formats relative times with minutes and hours", () => {
    assert.equal(relativeTime(new Date(NOW.getTime() - 30_000).toISOString(), NOW), "just now");
    assert.equal(relativeTime(new Date(NOW.getTime() - 5 * 60_000).toISOString(), NOW), "5 minutes ago");
    assert.equal(relativeTime(new Date(NOW.getTime() - 3 * 3_600_000).toISOString(), NOW), "3 hours ago");
  });

  it("distinguishes posting date from discovery date", () => {
    assert.equal(
      postedLabel({ posted_at: daysAgo(3), first_discovered_at: daysAgo(1) }, NOW),
      "Posted 3 days ago",
    );
    assert.equal(
      postedLabel({ posted_at: null, first_discovered_at: daysAgo(2) }, NOW),
      "Posting date unknown · found 2 days ago",
    );
    assert.equal(verifiedLabel({ last_verified_at: null }, NOW), "Not verified yet");
    assert.equal(verifiedLabel({ last_verified_at: daysAgo(0) }, NOW), "Verified today");
  });
});

describe("job badges and values", () => {
  it("chooses freshness badges, with stale and closed taking priority", () => {
    const base = {
      status: "active" as const,
      freshness: { status: "new" as const, age_days: 1, is_stale: false },
    };
    assert.deepEqual(freshnessBadge(base), { label: "New", tone: "success" });
    assert.equal(
      freshnessBadge({ ...base, freshness: { ...base.freshness, is_stale: true } }).label,
      "May be stale",
    );
    assert.equal(freshnessBadge({ ...base, status: "closed" }).label, "Closed");
    assert.equal(
      freshnessBadge({
        ...base,
        freshness: { status: "unknown_posting_date", age_days: null, is_stale: false },
      }).label,
      "Date unknown",
    );
  });

  it("formats salaries only from what was published", () => {
    assert.equal(formatSalary(null), null);
    assert.equal(formatSalary({ min: null, max: null, currency: null, period: null, text: null }), null);
    assert.equal(
      formatSalary({ min: 120000, max: 150000, currency: "USD", period: "year", text: null }),
      "$120,000–$150,000 / year",
    );
    assert.equal(
      formatSalary({ min: 50, max: null, currency: "EUR", period: "hour", text: null }),
      "From €50 / hour",
    );
    assert.equal(
      formatSalary({ min: null, max: 90000, currency: null, period: null, text: null }),
      "Up to 90,000",
    );
    assert.equal(
      formatSalary({ min: null, max: null, currency: null, period: null, text: " Competitive " }),
      "Competitive",
    );
  });

  it("formats experience requirements", () => {
    assert.equal(experienceLabel({ min_years: 2, max_years: 4, text: null }), "2–4 years");
    assert.equal(experienceLabel({ min_years: 3, max_years: null, text: null }), "3+ years");
    assert.equal(experienceLabel({ min_years: null, max_years: 1, text: null }), "Up to 1 year");
    assert.equal(experienceLabel({ min_years: null, max_years: null, text: "Senior" }), "Senior");
    assert.equal(experienceLabel({ min_years: null, max_years: null, text: null }), null);
  });
});

describe("misc", () => {
  it("humanizes and formats sizes", () => {
    assert.equal(humanize("full_time"), "Full time");
    assert.equal(humanize(""), "");
    assert.equal(formatBytes(512), "512 B");
    assert.equal(formatBytes(2048), "2.0 KB");
    assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MB");
  });

  it("knows terminal statuses for polling", () => {
    assert.ok(isExtractionTerminal("completed"));
    assert.ok(isExtractionTerminal("failed"));
    assert.ok(!isExtractionTerminal("processing"));
    assert.ok(isSearchRunTerminal("completed_with_errors"));
    assert.ok(!isSearchRunTerminal("running"));
  });

  it("numbers lines from 1", () => {
    assert.deepEqual(numberedLines("a\nb"), [
      { number: 1, text: "a" },
      { number: 2, text: "b" },
    ]);
    assert.deepEqual(numberedLines(""), []);
  });
});
