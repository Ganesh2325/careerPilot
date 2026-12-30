import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import * as agent from "../../lib/api/agent.ts";
import { ApiError } from "../../lib/api/errors.ts";
import { setApiClient } from "../../lib/api/instance.ts";
import * as jobs from "../../lib/api/jobs.ts";
import { EMPTY_FILTERS, jobListQuery, parseJobFilters, serializeJobFilters } from "../../lib/job-filters.ts";
import type { AgentSettings } from "../../lib/types.ts";
import { workflow } from "./agent-fixtures.ts";
import { errorBody, json, makeClient, mockFetch, USER, type Handler } from "./helpers.ts";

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

const MESSAGE = {
  id: "m1",
  role: "user",
  content: "Find jobs",
  workflow_id: null,
  created_at: "2026-03-10T12:00:00Z",
};

describe("agent endpoints", () => {
  it("chat sends only the provided fields with a bearer token", async () => {
    const { calls } = install({
      "POST /agent/chat/": () =>
        json(202, {
          conversation_id: "c1",
          user_message: MESSAGE,
          assistant_message: { ...MESSAGE, id: "m2", role: "assistant", workflow_id: "w1" },
          workflow: workflow(),
        }),
    });
    const first = await agent.sendChat({ message: "Find jobs" });
    assert.equal(first.workflow?.id, "w1");
    await agent.sendChat({ message: "And remote", conversation_id: "c1", search_profile_id: "sp1" });
    assert.equal(calls[0]?.url, "/api/v1/agent/chat/");
    assert.deepEqual(bodyOf(calls[0]?.body), { message: "Find jobs" });
    assert.deepEqual(bodyOf(calls[1]?.body), {
      message: "And remote",
      conversation_id: "c1",
      search_profile_id: "sp1",
    });
    assert.equal(calls[0]?.headers.get("Authorization"), "Bearer tok");
    assert.equal(calls[0]?.headers.get("Content-Type"), "application/json");
  });

  it("chat clarification responses have a null workflow", async () => {
    install({
      "POST /agent/chat/": () =>
        json(200, {
          conversation_id: "c1",
          user_message: MESSAGE,
          assistant_message: MESSAGE,
          workflow: null,
        }),
    });
    assert.equal((await agent.sendChat({ message: "jobs" })).workflow, null);
  });

  it("surfaces email_not_verified as an ApiError", async () => {
    install({ "POST /agent/chat/": () => errorBody(403, "email_not_verified", "Verify your email first.") });
    await assert.rejects(agent.sendChat({ message: "x" }), (e: unknown) => {
      assert.ok(e instanceof ApiError);
      assert.equal(e.code, "email_not_verified");
      assert.equal(e.status, 403);
      return true;
    });
  });

  it("uses trailing slashes and encodes ids on every path", async () => {
    const empty = { count: 0, next: null, previous: null, results: [] };
    const { calls } = install({
      "GET /agent/conversations/": () => json(200, empty),
      "GET /agent/conversations/c%2F1/": () =>
        json(200, { id: "c/1", title: "", messages: [], created_at: "" }),
      "GET /agent/workflows/": () => json(200, empty),
      "GET /agent/workflows/w1/": () => json(200, workflow()),
      "POST /agent/workflows/w1/cancel/": () => json(200, workflow({ status: "cancelled" })),
      "POST /agent/tasks/t1/retry/": () => json(200, workflow()),
      "GET /agent/activity/": () => json(200, { workflows_running: 0, agents: [], recent_tasks: [] }),
      "GET /agent/agents/": () => json(200, []),
      "GET /agent/usage/": () => json(200, {}),
    });
    await agent.listConversations(2);
    await agent.getConversation("c/1");
    await agent.listWorkflows({ page: 3, status: "failed" });
    await agent.listWorkflows();
    await agent.getWorkflow("w1");
    assert.equal((await agent.cancelWorkflow("w1")).status, "cancelled");
    await agent.retryTask("t1");
    await agent.getActivity();
    await agent.listAgents();
    await agent.getUsage(7);
    assert.deepEqual(
      calls.map((c) => `${c.method} ${c.url}`),
      [
        "GET /api/v1/agent/conversations/?page=2",
        "GET /api/v1/agent/conversations/c%2F1/",
        "GET /api/v1/agent/workflows/?page=3&status=failed",
        "GET /api/v1/agent/workflows/?page=1",
        "GET /api/v1/agent/workflows/w1/",
        "POST /api/v1/agent/workflows/w1/cancel/",
        "POST /api/v1/agent/tasks/t1/retry/",
        "GET /api/v1/agent/activity/",
        "GET /api/v1/agent/agents/",
        "GET /api/v1/agent/usage/?days=7",
      ],
    );
  });

  it("sends the events cursor as ?after= (including 0)", async () => {
    const { calls } = install({
      "GET /agent/workflows/w1/events/": () =>
        json(200, { events: [], next_after: 0, workflow_status: "running" }),
    });
    await agent.getWorkflowEvents("w1", 0);
    await agent.getWorkflowEvents("w1", 17);
    assert.equal(calls[0]?.url, "/api/v1/agent/workflows/w1/events/?after=0");
    assert.equal(calls[1]?.url, "/api/v1/agent/workflows/w1/events/?after=17");
  });

  it("retry on a task that is not failed raises 409", async () => {
    install({
      "POST /agent/tasks/t1/retry/": () =>
        errorBody(409, "task_not_failed", "Only failed tasks can be retried."),
    });
    await assert.rejects(agent.retryTask("t1"), (e: unknown) => e instanceof ApiError && e.status === 409);
  });

  it("reads and replaces the orchestrator settings with PUT", async () => {
    const settings: AgentSettings = {
      enabled_agents: ["matching_agent"],
      enabled_sources: ["mock"],
      max_jobs_per_run: 50,
      min_match_score: 60,
      max_shortlist: 10,
      max_tailored_resumes: 3,
      llm_explanations_enabled: false,
      daily_token_budget: 100000,
      concurrency: 2,
    };
    const { calls } = install({
      "GET /agent/settings/": () => json(200, settings),
      "PUT /agent/settings/": (call) => json(200, bodyOf(call.body)),
    });
    assert.deepEqual(await agent.getAgentSettings(), settings);
    assert.deepEqual(await agent.updateAgentSettings(settings), settings);
    assert.equal(calls[1]?.method, "PUT");
    assert.equal(calls[1]?.url, "/api/v1/agent/settings/");
    assert.deepEqual(bodyOf(calls[1]?.body), settings);
  });
});

describe("jobs match endpoints and filters", () => {
  it("gets the match report and reports no_match as a 404", async () => {
    const { calls } = install({
      "GET /jobs/j1/match/": [
        () => json(200, { job_id: "j1", score: 80 }),
        () => errorBody(404, "no_match", "Not evaluated."),
      ],
    });
    assert.equal((await jobs.getJobMatch("j1")).score, 80);
    await assert.rejects(
      jobs.getJobMatch("j1"),
      (e: unknown) => e instanceof ApiError && e.code === "no_match",
    );
    assert.equal(calls[0]?.url, "/api/v1/jobs/j1/match/");
  });

  it("sends ordering=-match_score and min_score to the job list", async () => {
    const { calls } = install({
      "GET /jobs/": () => json(200, { count: 0, next: null, previous: null, results: [] }),
    });
    await jobs.listJobs(jobListQuery({ ...EMPTY_FILTERS, ordering: "-match_score", min_score: 70 }));
    assert.equal(calls[0]?.url, "/api/v1/jobs/?min_score=70&ordering=-match_score&page=1&page_size=25");
  });

  it("parses, serializes and counts the min_score filter, including 0", () => {
    const filters = parseJobFilters(new URLSearchParams("min_score=0&ordering=-match_score"));
    assert.equal(filters.min_score, 0);
    assert.equal(filters.ordering, "-match_score");
    assert.equal(serializeJobFilters(filters), "min_score=0&ordering=-match_score");
    assert.equal(parseJobFilters(new URLSearchParams("min_score=101")).min_score, null);
    assert.equal(parseJobFilters(new URLSearchParams("min_score=abc")).min_score, null);
  });
});
