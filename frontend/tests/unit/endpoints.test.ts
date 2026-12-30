import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import * as account from "../../lib/api/account.ts";
import * as auth from "../../lib/api/auth.ts";
import { CSRF_HEADER } from "../../lib/api/client.ts";
import { setApiClient } from "../../lib/api/instance.ts";
import * as jobs from "../../lib/api/jobs.ts";
import * as profile from "../../lib/api/profile.ts";
import * as resumes from "../../lib/api/resumes.ts";
import { errorBody, json, makeClient, mockFetch, noContent, USER, type Handler } from "./helpers.ts";

function install(routes: Record<string, Handler | Handler[]>) {
  const mock = mockFetch(routes);
  const made = makeClient(mock.fetch);
  setApiClient(made.client);
  return { ...mock, ...made };
}

afterEach(() => setApiClient(null));

const bodyOf = (body: RequestInit["body"]): unknown =>
  typeof body === "string" ? JSON.parse(body) : undefined;

describe("auth endpoints", () => {
  it("login stores the access token in memory only", async () => {
    const { store, calls } = install({ "POST /auth/login/": () => json(200, { access: "acc", user: USER }) });
    await auth.login("ada@example.com", "correct horse battery");
    assert.equal(store.getAccessToken(), "acc");
    assert.deepEqual(bodyOf(calls[0]?.body), { email: "ada@example.com", password: "correct horse battery" });
    assert.equal(typeof (globalThis as { localStorage?: unknown }).localStorage, "undefined");
  });

  it("register sends the consents list", async () => {
    const { calls } = install({ "POST /auth/register/": () => json(202, { detail: "Check your email." }) });
    await auth.register({
      email: "a@b.co",
      password: "x".repeat(12),
      full_name: "A",
      consents: ["terms_and_privacy", "resume_processing"],
    });
    assert.deepEqual(bodyOf(calls[0]?.body), {
      email: "a@b.co",
      password: "x".repeat(12),
      full_name: "A",
      consents: ["terms_and_privacy", "resume_processing"],
    });
  });

  it("logout sends the CSRF header and clears the session even if the request fails", async () => {
    const { store, calls } = install({ "POST /auth/logout/": () => errorBody(500, "error", "Boom") });
    store.setSession("t", USER);
    await assert.rejects(auth.logout());
    assert.equal(calls[0]?.headers.get(CSRF_HEADER), "1");
    assert.equal(calls[0]?.credentials, "include");
    assert.equal(store.getAccessToken(), null);
    assert.equal(store.getSnapshot().status, "signed_out");
  });

  it("logout-all is authenticated and clears the session", async () => {
    const { store, calls } = install({ "POST /auth/logout-all/": () => noContent() });
    store.setSession("t", USER);
    await auth.logoutAll();
    assert.equal(calls[0]?.headers.get("Authorization"), "Bearer t");
    assert.equal(store.getSnapshot().status, "signed_out");
  });

  it("password reset confirm maps the new password field", async () => {
    const { calls } = install({ "POST /auth/password-reset/confirm/": () => json(200, { detail: "ok" }) });
    await auth.confirmPasswordReset("u", "t", "new-password-1");
    assert.deepEqual(bodyOf(calls[0]?.body), { uid: "u", token: "t", new_password: "new-password-1" });
    assert.equal(calls[0]?.headers.get("Authorization"), null);
  });

  it("updateMe refreshes the user in the session", async () => {
    const { store } = install({ "PATCH /auth/me/": () => json(200, { ...USER, full_name: "Ada K." }) });
    store.setSession("t", USER);
    await auth.updateMe({ full_name: "Ada K." });
    assert.equal(store.getSnapshot().user?.full_name, "Ada K.");
  });
});

describe("account endpoints", () => {
  it("delete account posts the password and signs out", async () => {
    const { store, calls } = install({ "POST /account/delete/": () => noContent() });
    store.setSession("t", USER);
    await account.deleteAccount("pw");
    assert.deepEqual(bodyOf(calls[0]?.body), { password: "pw" });
    assert.equal(store.getSnapshot().status, "signed_out");
  });

  it("consent change posts purpose and granted", async () => {
    const { store, calls } = install({ "POST /account/consents/": () => json(200, []) });
    store.setSession("t", USER);
    await account.setConsent("ai_processing", true);
    assert.deepEqual(bodyOf(calls[0]?.body), { purpose: "ai_processing", granted: true });
  });
});

describe("profile endpoints", () => {
  it("listAllFacts follows pagination", async () => {
    const fact = (id: string) => ({ id, fact_type: "skill", status: "verified", payload: { name: id } });
    const { store, calls } = install({
      "GET /profile/facts/": [
        () =>
          json(200, {
            count: 3,
            next: "/api/v1/profile/facts/?page=2",
            previous: null,
            results: [fact("a"), fact("b")],
          }),
        () => json(200, { count: 3, next: null, previous: "x", results: [fact("c")] }),
      ],
    });
    store.setSession("t", USER);
    const facts = await profile.listAllFacts({ status: "verified" });
    assert.deepEqual(
      facts.map((f) => f.id),
      ["a", "b", "c"],
    );
    assert.equal(calls[0]?.url, "/api/v1/profile/facts/?status=verified&page=1&page_size=100");
    assert.equal(calls[1]?.url, "/api/v1/profile/facts/?status=verified&page=2&page_size=100");
  });

  it("review always sends both lists", async () => {
    const { store, calls } = install({
      "POST /profile/facts/review/": () => json(200, { verified: 1, rejected: 0, needs_edit: {} }),
    });
    store.setSession("t", USER);
    await profile.reviewFacts({ verify: ["a"] });
    assert.deepEqual(bodyOf(calls[0]?.body), { verify: ["a"], reject: [] });
  });
});

describe("resume endpoints", () => {
  it("upload sends multipart with file and optional resume_id", async () => {
    const { store, calls } = install({
      "POST /resumes/upload/": () => json(201, { id: "v", duplicate: false }),
    });
    store.setSession("t", USER);
    await resumes.uploadResume(new Blob(["x"]), "cv.pdf", "resume-1");
    const body = calls[0]?.body;
    assert.ok(body instanceof FormData);
    assert.equal(body.get("resume_id"), "resume-1");
    const file = body.get("file");
    assert.ok(file instanceof Blob);
    assert.equal(calls[0]?.headers.get("Content-Type"), null);
  });

  it("permanent delete adds ?permanent=true", async () => {
    const { store, calls } = install({ "DELETE /resumes/r1/": () => noContent() });
    store.setSession("t", USER);
    await resumes.deleteResume("r1", true);
    await resumes.deleteResume("r1", false);
    assert.equal(calls[0]?.url, "/api/v1/resumes/r1/?permanent=true");
    assert.equal(calls[1]?.url, "/api/v1/resumes/r1/");
  });

  it("encodes ids in paths", async () => {
    const { store, calls } = install({ "GET /resumes/versions/a%2Fb/": () => json(200, {}) });
    store.setSession("t", USER);
    await resumes.getResumeVersion("a/b");
    assert.equal(calls[0]?.url, "/api/v1/resumes/versions/a%2Fb/");
  });
});

describe("jobs endpoints", () => {
  it("reject sends the optional reason", async () => {
    const { store, calls } = install({ "POST /jobs/j1/reject/": () => json(200, { id: "j1" }) });
    store.setSession("t", USER);
    await jobs.rejectJob("j1", "Too far");
    await jobs.rejectJob("j1");
    assert.deepEqual(bodyOf(calls[0]?.body), { reason: "Too far" });
    assert.deepEqual(bodyOf(calls[1]?.body), {});
  });

  it("duplicate resolution posts other_id and decision", async () => {
    const { store, calls } = install({ "POST /jobs/j1/duplicates/resolve/": () => json(200, { id: "j1" }) });
    store.setSession("t", USER);
    await jobs.resolveDuplicate("j1", "j2", "not_duplicate");
    assert.deepEqual(bodyOf(calls[0]?.body), { other_id: "j2", decision: "not_duplicate" });
  });

  it("import-url surfaces typed errors", async () => {
    const { store } = install({
      "POST /jobs/import-url/": () => errorBody(400, "unsafe_url", "This URL is not allowed."),
    });
    store.setSession("t", USER);
    await assert.rejects(jobs.importJobFromUrl("http://127.0.0.1/"), (e: unknown) => {
      return e instanceof Error && "code" in e && e.code === "unsafe_url";
    });
  });

  it("search posts the run input", async () => {
    const { store, calls } = install({
      "POST /jobs/search/": () => json(202, { id: "run", status: "pending" }),
    });
    store.setSession("t", USER);
    const run = await jobs.startJobSearch({ keywords: ["python"], sources: ["greenhouse"] });
    assert.equal(run.id, "run");
    assert.deepEqual(bodyOf(calls[0]?.body), { keywords: ["python"], sources: ["greenhouse"] });
  });
});
