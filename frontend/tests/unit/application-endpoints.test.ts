import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import * as applications from "../../lib/api/applications.ts";
import { ApiError } from "../../lib/api/errors.ts";
import { setApiClient } from "../../lib/api/instance.ts";
import { errorBody, json, makeClient, mockFetch, noContent, USER, type Handler } from "./helpers.ts";

function install(routes: Record<string, Handler | Handler[]>) {
  const mock = mockFetch(routes);
  const made = makeClient(mock.fetch);
  made.store.setSession("tok", USER);
  setApiClient(made.client);
  return mock;
}

afterEach(() => setApiClient(null));

const ok: Handler = () => json(200, {});

describe("application endpoints", () => {
  it("records an earlier submission and a separate-vacancy decision", async () => {
    const base = "/applications/a1/";
    const { calls } = install({
      [`POST ${base}mark-submitted/`]: ok,
      [`POST ${base}confirm-separate/`]: ok,
    });
    await applications.markSubmitted("a1", "REF", true);
    await applications.confirmSeparate("a1");
    assert.deepEqual(
      calls.map((call) => JSON.parse(String(call.body))),
      [{ confirmation_reference: "REF", already_submitted: true }, {}],
    );
  });

  it("uses the contract's methods, paths and bodies", async () => {
    const base = "/applications/a1/";
    const { calls } = install({
      "GET /applications/": ok,
      "GET /applications/metrics/": ok,
      "POST /applications/": ok,
      [`GET ${base}`]: ok,
      [`PATCH ${base}`]: ok,
      [`DELETE ${base}`]: () => noContent(),
      [`POST ${base}prepare/`]: ok,
      [`POST ${base}answers/`]: ok,
      [`POST ${base}questions/`]: ok,
      [`DELETE ${base}questions/q1/`]: ok,
      [`POST ${base}cover-letter/`]: ok,
      [`POST ${base}approve/`]: ok,
      [`POST ${base}revoke-approval/`]: ok,
      [`POST ${base}reject/`]: ok,
      [`POST ${base}withdraw/`]: ok,
      [`POST ${base}mark-submitted/`]: ok,
      [`POST ${base}status/`]: ok,
      [`GET ${base}cover-letter/export/`]: ok,
    });
    await applications.listApplications({ status: "approved", page: 1 });
    await applications.getApplicationMetrics();
    await applications.createApplication("j1");
    await applications.getApplication("a1");
    await applications.updateApplication("a1", { next_followup_at: null });
    await applications.deleteApplication("a1");
    await applications.prepareApplication("a1");
    await applications.saveAnswers("a1", [{ question_id: "q1", text: "x", confirm: true }]);
    await applications.addQuestion("a1", { label: "L", field_type: "text", required: true });
    await applications.deleteQuestion("a1", "q1");
    await applications.editCoverLetter("a1", "Hi");
    await applications.regenerateCoverLetter("a1", { tone: "direct", length: "short" });
    await applications.approveApplication("a1", "sum");
    await applications.revokeApproval("a1");
    await applications.rejectApplication("a1");
    await applications.withdrawApplication("a1", "why");
    await applications.markSubmitted("a1");
    await applications.markSubmitted("a1", "REF");
    await applications.updateStatus("a1", "assessment", "n");
    await applications.exportCoverLetter("a1", "docx");

    assert.equal(calls[0]?.url, "/api/v1/applications/?status=approved&page=1");
    assert.equal(calls.at(-1)?.url, `/api/v1${base}cover-letter/export/?format=docx`);
    const bodies = calls.map((c) => (typeof c.body === "string" ? JSON.parse(c.body) : undefined));
    assert.deepEqual(bodies[2], { job_id: "j1" });
    assert.deepEqual(bodies[4], { next_followup_at: null });
    assert.deepEqual(bodies[10], { text: "Hi" });
    assert.deepEqual(bodies[11], { regenerate: true, tone: "direct", length: "short" });
    assert.deepEqual(bodies[12], { checksum: "sum" });
    assert.deepEqual(bodies[14], {});
    assert.deepEqual(bodies[16], {});
    assert.deepEqual(bodies[17], { confirmation_reference: "REF" });
    assert.deepEqual(bodies[18], { status: "assessment", note: "n" });
  });

  it("surfaces 409 review_changed as an ApiError", async () => {
    install({ "POST /applications/a1/approve/": () => errorBody(409, "review_changed", "Changed.") });
    await assert.rejects(applications.approveApplication("a1", "old"), (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.code, "review_changed");
      return true;
    });
  });
});
