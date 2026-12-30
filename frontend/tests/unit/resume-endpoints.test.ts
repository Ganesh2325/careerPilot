import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import { ApiError } from "../../lib/api/errors.ts";
import { setApiClient } from "../../lib/api/instance.ts";
import * as resumes from "../../lib/api/resumes.ts";
import { generation } from "./resume-fixtures.ts";
import { errorBody, json, makeClient, mockFetch, noContent, USER, type Handler } from "./helpers.ts";

function install(routes: Record<string, Handler | Handler[]>) {
  const mock = mockFetch(routes);
  const made = makeClient(mock.fetch);
  made.store.setSession("tok", USER);
  setApiClient(made.client);
  return { ...mock, ...made };
}

afterEach(() => setApiClient(null));

const bodyOf = (body: RequestInit["body"]): unknown =>
  typeof body === "string" ? JSON.parse(body) : undefined;

function file(content: string, type: string, filename: string): Response {
  return new Response(content, {
    status: 200,
    headers: { "Content-Type": type, "Content-Disposition": `attachment; filename="${filename}"` },
  });
}

describe("resume tailoring endpoints", () => {
  it("reads the master document with a bearer token and a trailing slash", async () => {
    const { calls } = install({
      "GET /resumes/document/": () =>
        json(200, {
          document: generation().document,
          layout: generation().layout,
          profile_version: 3,
          verified_facts: 12,
        }),
    });
    const result = await resumes.getMasterDocument();
    assert.equal(result.verified_facts, 12);
    assert.equal(calls[0]?.url, "/api/v1/resumes/document/");
    assert.equal(calls[0]?.headers.get("Authorization"), "Bearer tok");
  });

  it("turns 422 no_verified_facts into an ApiError with that code", async () => {
    install({
      "GET /resumes/document/": () => errorBody(422, "no_verified_facts", "Verify some facts first."),
    });
    await assert.rejects(resumes.getMasterDocument(), (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 422);
      assert.equal(error.code, "no_verified_facts");
      return true;
    });
  });

  it("exports the master document with format= and the file's Accept type", async () => {
    const { calls } = install({
      "GET /resumes/document/export/": (call) =>
        call.url.includes("format=docx")
          ? file("DOCX", "application/octet-stream", "ada.docx")
          : file("PDF", "application/pdf", "ada.pdf"),
    });
    const pdf = await resumes.exportMasterDocument("pdf");
    const docx = await resumes.exportMasterDocument("docx");
    assert.equal(calls[0]?.url, "/api/v1/resumes/document/export/?format=pdf");
    assert.equal(calls[1]?.url, "/api/v1/resumes/document/export/?format=docx");
    assert.equal(pdf.filename, "ada.pdf");
    assert.equal(await pdf.blob.text(), "PDF");
    assert.equal(docx.filename, "ada.docx");
    assert.equal(calls[0]?.headers.get("Accept"), "application/pdf, application/json");
    assert.match(calls[1]?.headers.get("Accept") ?? "", /wordprocessingml\.document, application\/json$/);
    assert.equal(calls[0]?.headers.get("Authorization"), "Bearer tok");
  });

  it("an export error body still becomes an ApiError", async () => {
    install({
      "GET /resumes/generations/g1/export/": () => errorBody(409, "not_completed", "Not ready."),
    });
    await assert.rejects(resumes.exportGeneration("g1", "pdf"), { code: "not_completed", status: 409 });
  });

  it("tailor sends only the given options; force only when true", async () => {
    const { calls } = install({
      "POST /resumes/tailor/": [
        () => json(202, generation({ status: "pending" })),
        () => json(200, generation()),
      ],
    });
    const first = await resumes.tailorResume({ job_id: "j1" });
    assert.equal(first.status, "pending");
    await resumes.tailorResume({ job_id: "j1", page_limit: 1, page_size: "LETTER", force: true });
    assert.equal(calls[0]?.url, "/api/v1/resumes/tailor/");
    assert.equal(calls[0]?.method, "POST");
    assert.deepEqual(bodyOf(calls[0]?.body), { job_id: "j1" });
    assert.deepEqual(bodyOf(calls[1]?.body), {
      job_id: "j1",
      page_limit: 1,
      page_size: "LETTER",
      force: true,
    });
    assert.equal(calls[0]?.headers.get("Content-Type"), "application/json");
  });

  it("tailor passes 403 email_not_verified through", async () => {
    install({ "POST /resumes/tailor/": () => errorBody(403, "email_not_verified", "Verify your email.") });
    await assert.rejects(resumes.tailorResume({ job_id: "j1", force: false }), {
      code: "email_not_verified",
    });
  });

  it("lists generations with job_id, status, accepted and page filters", async () => {
    const page = { count: 0, next: null, previous: null, results: [] };
    const { calls } = install({ "GET /resumes/generations/": () => json(200, page) });
    await resumes.listGenerations();
    await resumes.listGenerations({ job_id: "j 1", status: "completed", accepted: false, page: 2 });
    await resumes.listGenerations({ accepted: true });
    assert.equal(calls[0]?.url, "/api/v1/resumes/generations/?page=1");
    const second = new URL(calls[1]?.url ?? "", "http://x");
    assert.equal(second.pathname, "/api/v1/resumes/generations/");
    assert.equal(second.searchParams.get("job_id"), "j 1");
    assert.equal(second.searchParams.get("status"), "completed");
    assert.equal(second.searchParams.get("accepted"), "false");
    assert.equal(second.searchParams.get("page"), "2");
    assert.equal(calls[2]?.url, "/api/v1/resumes/generations/?accepted=true&page=1");
  });

  it("detail, delete, accept and export use the generation path with trailing slashes", async () => {
    const { calls } = install({
      "GET /resumes/generations/g%2F1/": () => json(200, generation()),
      "DELETE /resumes/generations/g1/": () => noContent(),
      "POST /resumes/generations/g1/accept/": () => json(200, generation({ saved_version_id: "v9" })),
      "GET /resumes/generations/g1/export/": () => file("PDF", "application/pdf", "acme.pdf"),
    });
    await resumes.getGeneration("g/1");
    await resumes.deleteGeneration("g1");
    const accepted = await resumes.acceptGeneration("g1");
    const exported = await resumes.exportGeneration("g1", "pdf");
    assert.equal(calls[0]?.url, "/api/v1/resumes/generations/g%2F1/");
    assert.equal(calls[1]?.method, "DELETE");
    assert.equal(calls[2]?.method, "POST");
    assert.equal(accepted.saved_version_id, "v9");
    assert.equal(calls[3]?.url, "/api/v1/resumes/generations/g1/export/?format=pdf");
    assert.equal(exported.filename, "acme.pdf");
  });

  it("accept passes 409 quality_blocked through", async () => {
    install({
      "POST /resumes/generations/g1/accept/": () =>
        errorBody(409, "quality_blocked", "Quality checks failed."),
    });
    await assert.rejects(resumes.acceptGeneration("g1"), { status: 409, code: "quality_blocked" });
  });

  it("reverts and restores a change; 409 not_revertible is an ApiError", async () => {
    const { calls } = install({
      "POST /resumes/generations/g1/changes/c1/revert/": () => json(200, generation()),
      "POST /resumes/generations/g1/changes/c1/restore/": () => json(200, generation()),
      "POST /resumes/generations/g1/changes/c2/revert/": () =>
        errorBody(409, "not_revertible", "This change cannot be reverted."),
    });
    await resumes.revertChange("g1", "c1");
    await resumes.restoreChange("g1", "c1");
    await assert.rejects(resumes.revertChange("g1", "c2"), { code: "not_revertible" });
    assert.equal(calls[0]?.url, "/api/v1/resumes/generations/g1/changes/c1/revert/");
    assert.equal(calls[1]?.url, "/api/v1/resumes/generations/g1/changes/c1/restore/");
    assert.equal(calls[0]?.method, "POST");
  });
});
