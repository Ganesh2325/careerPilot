import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  buildQueryString,
  buildUrl,
  CSRF_HEADER,
  filenameFromDisposition,
  normalizePath,
} from "../../lib/api/client.ts";
import { ApiError } from "../../lib/api/errors.ts";
import { deferred, errorBody, json, makeClient, mockFetch, noContent, USER } from "./helpers.ts";

const refreshed = (access: string) => () => json(200, { access, user: USER });

describe("URL building", () => {
  it("always ends API paths with a trailing slash", () => {
    assert.equal(normalizePath("/auth/me"), "/auth/me/");
    assert.equal(normalizePath("auth/me/"), "/auth/me/");
    assert.equal(normalizePath("/jobs/abc/save/"), "/jobs/abc/save/");
  });

  it("adds the slash before the query string", () => {
    assert.equal(buildUrl("/api/v1/", "/jobs", { page: 2 }), "/api/v1/jobs/?page=2");
  });

  it("skips empty values and joins arrays with commas", () => {
    assert.equal(
      buildQueryString({ q: "", a: undefined, b: null, work_mode: ["remote", "hybrid"], n: 0, flag: false }),
      "?work_mode=remote%2Chybrid&n=0&flag=false",
    );
    assert.equal(buildQueryString({ empty: [] }), "");
    assert.equal(buildQueryString(undefined), "");
  });

  it("reads filenames from Content-Disposition", () => {
    assert.equal(filenameFromDisposition('attachment; filename="cv.pdf"'), "cv.pdf");
    assert.equal(filenameFromDisposition("attachment; filename=cv.pdf"), "cv.pdf");
    assert.equal(filenameFromDisposition("attachment; filename*=UTF-8''r%C3%A9sum%C3%A9.pdf"), "résumé.pdf");
    assert.equal(filenameFromDisposition(null), null);
  });
});

describe("request basics", () => {
  it("sends credentials, Accept, bearer token and JSON content type", async () => {
    const { fetch, calls } = mockFetch({ "PATCH /auth/me/": () => json(200, USER) });
    const { client, store } = makeClient(fetch);
    store.setSession("token-1", USER);

    const user = await client.request("/auth/me/", { method: "PATCH", json: { full_name: "Ada" } });

    assert.deepEqual(user, USER);
    const call = calls[0];
    assert.ok(call);
    assert.equal(call.url, "/api/v1/auth/me/");
    assert.equal(call.credentials, "include");
    assert.equal(call.headers.get("Authorization"), "Bearer token-1");
    assert.equal(call.headers.get("Content-Type"), "application/json");
    assert.equal(call.headers.get("Accept"), "application/json");
    assert.equal(call.body, JSON.stringify({ full_name: "Ada" }));
  });

  it("does not attach the token when auth is false", async () => {
    const { fetch, calls } = mockFetch({ "POST /auth/login/": () => json(200, { access: "a", user: USER }) });
    const { client, store } = makeClient(fetch);
    store.setSession("old", USER);
    await client.request("/auth/login/", { method: "POST", json: {}, auth: false });
    assert.equal(calls[0]?.headers.get("Authorization"), null);
  });

  it("leaves Content-Type unset for multipart bodies so the browser adds the boundary", async () => {
    const { fetch, calls } = mockFetch({ "POST /resumes/upload/": () => json(201, { duplicate: false }) });
    const { client, store } = makeClient(fetch);
    store.setSession("t", USER);
    const form = new FormData();
    form.append("file", new Blob(["hello"], { type: "text/plain" }), "cv.txt");

    await client.request("/resumes/upload/", { method: "POST", formData: form });

    const call = calls[0];
    assert.ok(call);
    assert.equal(call.headers.get("Content-Type"), null);
    assert.ok(call.body instanceof FormData);
  });

  it("returns undefined for 204 responses", async () => {
    const { fetch } = mockFetch({ "DELETE /profile/facts/1/": () => noContent() });
    const { client, store } = makeClient(fetch);
    store.setSession("t", USER);
    assert.equal(await client.request("/profile/facts/1/", { method: "DELETE" }), undefined);
  });

  it("adds X-Request-ID when a generator is configured", async () => {
    const { fetch, calls } = mockFetch({ "GET /dashboard/summary/": () => json(200, {}) });
    const { client } = makeClient(fetch, { requestId: () => "req-123" });
    await client.request("/dashboard/summary/", { auth: false });
    assert.equal(calls[0]?.headers.get("X-Request-ID"), "req-123");
  });
});

describe("error parsing", () => {
  it("turns the error envelope into a typed ApiError", async () => {
    const { fetch } = mockFetch({
      "POST /profile/facts/": () =>
        errorBody(400, "validation_error", "Some fields are invalid.", { payload: { title: ["Too long."] } }),
    });
    const { client, store } = makeClient(fetch);
    store.setSession("t", USER);

    await assert.rejects(
      client.request("/profile/facts/", { method: "POST", json: {} }),
      (error: unknown) => {
        assert.ok(error instanceof ApiError);
        assert.equal(error.status, 400);
        assert.equal(error.code, "validation_error");
        assert.equal(error.message, "Some fields are invalid.");
        assert.deepEqual(error.details, { payload: { title: ["Too long."] } });
        assert.deepEqual(error.fieldErrors, { "payload.title": ["Too long."] });
        return true;
      },
    );
  });

  it("falls back to a status-based error when the body is not the envelope", async () => {
    const { fetch } = mockFetch({
      "GET /jobs/": () =>
        new Response("<html>Bad gateway</html>", { status: 502, headers: { "Content-Type": "text/html" } }),
    });
    const { client } = makeClient(fetch);
    await assert.rejects(client.request("/jobs/", { auth: false }), (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 502);
      assert.equal(error.code, "http_502");
      return true;
    });
  });

  it("maps fetch failures to a network ApiError with status 0", async () => {
    const { client } = makeClient(async () => {
      throw new TypeError("fetch failed");
    });
    await assert.rejects(client.request("/auth/me/"), (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 0);
      assert.equal(error.code, "network_error");
      return true;
    });
  });
});

describe("refresh", () => {
  it("sends the CSRF header and credentials, and stores the new session", async () => {
    const { fetch, calls } = mockFetch({ "POST /auth/refresh/": refreshed("fresh") });
    const { client, store } = makeClient(fetch);

    const session = await client.refresh();

    assert.equal(session?.access, "fresh");
    assert.equal(store.getAccessToken(), "fresh");
    assert.equal(store.getSnapshot().status, "authenticated");
    assert.equal(store.getSnapshot().user?.email, USER.email);
    const call = calls[0];
    assert.ok(call);
    assert.equal(call.headers.get(CSRF_HEADER), "1");
    assert.equal(call.credentials, "include");
    assert.equal(call.headers.get("Authorization"), null);
  });

  it("resolves null and signs out when the refresh cookie is rejected", async () => {
    let expired = 0;
    const { fetch } = mockFetch({
      "POST /auth/refresh/": () => errorBody(401, "session_expired", "Sign in again."),
    });
    const { client, store } = makeClient(fetch, { onSessionExpired: () => (expired += 1) });

    assert.equal(await client.refresh(), null);
    assert.equal(store.getSnapshot().status, "signed_out");
    assert.equal(store.getAccessToken(), null);
    assert.equal(expired, 1);
  });

  it("throws (without signing out) when the refresh fails for another reason", async () => {
    const { fetch } = mockFetch({ "POST /auth/refresh/": () => errorBody(503, "unavailable", "Down.") });
    const { client, store } = makeClient(fetch);
    store.setSession("t", USER);
    await assert.rejects(client.refresh(), (e: unknown) => e instanceof ApiError && e.status === 503);
    assert.equal(store.getSnapshot().status, "authenticated");
  });

  it("runs refresh inside the configured cross-tab lock", async () => {
    let locked = 0;
    const { fetch } = mockFetch({ "POST /auth/refresh/": refreshed("t") });
    const { client } = makeClient(fetch, {
      refreshLock: async (task) => {
        locked += 1;
        return task();
      },
    });
    await client.refresh();
    assert.equal(locked, 1);
  });
});

describe("401 handling", () => {
  it("refreshes once and retries the request with the new token", async () => {
    const { fetch, calls } = mockFetch({
      "GET /profile/": [
        () => errorBody(401, "token_not_valid", "Expired."),
        () => json(200, { headline: "Hi" }),
      ],
      "POST /auth/refresh/": refreshed("new-token"),
    });
    const { client, store } = makeClient(fetch);
    store.setSession("old-token", USER);

    const profile = await client.request<{ headline: string }>("/profile/");

    assert.equal(profile.headline, "Hi");
    assert.deepEqual(
      calls.map((c) => `${c.method} ${c.url}`),
      ["GET /api/v1/profile/", "POST /api/v1/auth/refresh/", "GET /api/v1/profile/"],
    );
    assert.equal(calls[0]?.headers.get("Authorization"), "Bearer old-token");
    assert.equal(calls[2]?.headers.get("Authorization"), "Bearer new-token");
  });

  it("shares one refresh between concurrent 401s", async () => {
    const gate = deferred<void>();
    let refreshCalls = 0;
    const { fetch, calls } = mockFetch({
      "GET /profile/": (call) =>
        call.headers.get("Authorization") === "Bearer new"
          ? json(200, { ok: "profile" })
          : errorBody(401, "x", "x"),
      "GET /resumes/": (call) =>
        call.headers.get("Authorization") === "Bearer new"
          ? json(200, { ok: "resumes" })
          : errorBody(401, "x", "x"),
      "GET /dashboard/summary/": (call) =>
        call.headers.get("Authorization") === "Bearer new"
          ? json(200, { ok: "dash" })
          : errorBody(401, "x", "x"),
      "POST /auth/refresh/": async () => {
        refreshCalls += 1;
        await gate.promise;
        return json(200, { access: "new", user: USER });
      },
    });
    const { client, store } = makeClient(fetch);
    store.setSession("old", USER);

    const pending = Promise.all([
      client.request<{ ok: string }>("/profile/"),
      client.request<{ ok: string }>("/resumes/"),
      client.request<{ ok: string }>("/dashboard/summary/"),
    ]);
    // Let all three first attempts fail and join the refresh before it resolves.
    await new Promise((r) => setTimeout(r, 10));
    gate.resolve();
    const results = await pending;

    assert.deepEqual(
      results.map((r) => r.ok),
      ["profile", "resumes", "dash"],
    );
    assert.equal(refreshCalls, 1);
    assert.equal(calls.filter((c) => c.url.endsWith("/auth/refresh/")).length, 1);
  });

  it("starts a new refresh after the previous one settled", async () => {
    const { fetch } = mockFetch({ "POST /auth/refresh/": [refreshed("a"), refreshed("b")] });
    const { client, store } = makeClient(fetch);
    await client.refresh();
    await client.refresh();
    assert.equal(store.getAccessToken(), "b");
  });

  it("signs out and throws session_expired when the refresh is rejected", async () => {
    let expired = 0;
    const { fetch, calls } = mockFetch({
      "GET /profile/": () => errorBody(401, "token_not_valid", "Expired."),
      "POST /auth/refresh/": () => errorBody(401, "session_expired", "Sign in again."),
    });
    const { client, store } = makeClient(fetch, { onSessionExpired: () => (expired += 1) });
    store.setSession("old", USER);

    await assert.rejects(client.request("/profile/"), (error: unknown) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 401);
      assert.equal(error.code, "session_expired");
      return true;
    });
    assert.equal(store.getSnapshot().status, "signed_out");
    assert.equal(expired, 1);
    assert.equal(calls.length, 2, "no retry after a failed refresh");
  });

  it("does not loop when the retried request is still 401", async () => {
    const { fetch, calls } = mockFetch({
      "GET /profile/": () => errorBody(401, "token_not_valid", "Still bad."),
      "POST /auth/refresh/": refreshed("new"),
    });
    const { client, store } = makeClient(fetch);
    store.setSession("old", USER);

    await assert.rejects(
      client.request("/profile/"),
      (e: unknown) => e instanceof ApiError && e.status === 401,
    );
    assert.equal(calls.length, 3);
    assert.equal(store.getSnapshot().status, "signed_out");
  });

  it("does not refresh for unauthenticated requests", async () => {
    const { fetch, calls } = mockFetch({
      "POST /auth/login/": () => errorBody(401, "invalid_credentials", "Email or password is incorrect."),
    });
    const { client } = makeClient(fetch);
    await assert.rejects(
      client.request("/auth/login/", { method: "POST", json: {}, auth: false }),
      (e: unknown) => e instanceof ApiError && e.code === "invalid_credentials",
    );
    assert.equal(calls.length, 1);
  });

  it("reuses a token another request already refreshed instead of refreshing again", async () => {
    const first = deferred<void>();
    const { fetch, calls } = mockFetch({
      "GET /profile/": async (call) => {
        if (call.headers.get("Authorization") === "Bearer old") {
          await first.promise;
          return errorBody(401, "x", "x");
        }
        return json(200, { ok: true });
      },
      "POST /auth/refresh/": refreshed("new"),
    });
    const { client, store } = makeClient(fetch);
    store.setSession("old", USER);
    const pending = client.request("/profile/");
    // While the request is in flight, another part of the app refreshes the session.
    await client.refresh();
    first.resolve();
    await pending;
    assert.equal(calls.filter((c) => c.url.endsWith("/auth/refresh/")).length, 1);
  });
});

describe("download", () => {
  it("returns the blob and filename, with auth", async () => {
    const { fetch, calls } = mockFetch({
      "GET /resumes/versions/v1/file/": () =>
        new Response("PDFDATA", {
          status: 200,
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="cv.pdf"',
          },
        }),
    });
    const { client, store } = makeClient(fetch);
    store.setSession("t", USER);
    const result = await client.download("/resumes/versions/v1/file/");
    assert.equal(result.filename, "cv.pdf");
    assert.equal(await result.blob.text(), "PDFDATA");
    assert.equal(calls[0]?.headers.get("Authorization"), "Bearer t");
  });
});
