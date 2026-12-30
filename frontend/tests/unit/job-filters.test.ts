import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  activeFilterCount,
  EMPTY_FILTERS,
  jobListQuery,
  pageCount,
  parseJobFilters,
  serializeJobFilters,
  updateFilters,
} from "../../lib/job-filters.ts";
import { buildQueryString } from "../../lib/api/client.ts";

describe("job filters", () => {
  it("parses a full query string", () => {
    const filters = parseJobFilters(
      new URLSearchParams(
        "q=python&company=Acme&location=Berlin&work_mode=remote,hybrid,bogus&source=greenhouse&freshness_days=7&status=active&user_state=saved&include_rejected=true&ordering=-posted_at&page=3",
      ),
    );
    assert.deepEqual(filters, {
      q: "python",
      company: "Acme",
      location: "Berlin",
      work_mode: ["remote", "hybrid"],
      source: "greenhouse",
      freshness_days: 7,
      min_score: null,
      status: "active",
      user_state: "saved",
      include_rejected: true,
      ordering: "-posted_at",
      page: 3,
    });
  });

  it("falls back to defaults for invalid values", () => {
    const filters = parseJobFilters(
      new URLSearchParams("status=open&user_state=x&ordering=salary&page=-2&freshness_days=abc"),
    );
    assert.deepEqual(filters, EMPTY_FILTERS);
  });

  it("round-trips through the URL and omits defaults", () => {
    assert.equal(serializeJobFilters(EMPTY_FILTERS), "");
    const filters = { ...EMPTY_FILTERS, q: "data engineer", work_mode: ["remote" as const], page: 2 };
    const text = serializeJobFilters(filters);
    assert.equal(text, "q=data+engineer&work_mode=remote&page=2");
    assert.deepEqual(parseJobFilters(new URLSearchParams(text)), filters);
  });

  it("builds the API query with page size 25 and comma-joined work modes", () => {
    const query = jobListQuery({ ...EMPTY_FILTERS, work_mode: ["remote", "onsite"], freshness_days: 3 });
    assert.equal(
      buildQueryString(query),
      "?work_mode=remote%2Consite&freshness_days=3&ordering=-first_discovered_at&page=1&page_size=25",
    );
  });

  it("includes rejected jobs when viewing the rejected state", () => {
    assert.equal(jobListQuery({ ...EMPTY_FILTERS, user_state: "rejected" }).include_rejected, "true");
    assert.equal(jobListQuery(EMPTY_FILTERS).include_rejected, undefined);
  });

  it("resets to page 1 when a filter changes, but not when paging", () => {
    const onPage3 = { ...EMPTY_FILTERS, page: 3 };
    assert.equal(updateFilters(onPage3, { q: "go" }).page, 1);
    assert.equal(updateFilters(onPage3, { page: 4 }).page, 4);
  });

  it("counts active filters and pages", () => {
    assert.equal(activeFilterCount(EMPTY_FILTERS), 0);
    assert.equal(
      activeFilterCount({ ...EMPTY_FILTERS, q: "x", work_mode: ["remote"], include_rejected: true }),
      3,
    );
    assert.equal(pageCount(0), 1);
    assert.equal(pageCount(25), 1);
    assert.equal(pageCount(26), 2);
  });
});
