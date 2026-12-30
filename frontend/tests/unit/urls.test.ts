import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { displayHost, safeExternalUrl } from "../../lib/urls.ts";

describe("safeExternalUrl", () => {
  it("allows only absolute http(s) URLs", () => {
    assert.equal(safeExternalUrl("https://jobs.example.com/1"), "https://jobs.example.com/1");
    assert.equal(safeExternalUrl(" http://example.com "), "http://example.com/");
    assert.equal(safeExternalUrl("javascript:alert(1)"), null);
    assert.equal(safeExternalUrl("data:text/html,hi"), null);
    assert.equal(safeExternalUrl("/relative"), null);
    assert.equal(safeExternalUrl(""), null);
    assert.equal(safeExternalUrl(null), null);
  });

  it("shows the host", () => {
    assert.equal(displayHost("https://boards.greenhouse.io/acme/jobs/1"), "boards.greenhouse.io");
    assert.equal(displayHost("mailto:x@y.z"), null);
  });
});
