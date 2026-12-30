import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ApiError } from "../../lib/api/errors.ts";
import {
  followWorkflowEvents,
  isRetryableError,
  parseWorkflowFrame,
  pollWorkflowEvents,
  toWorkflowEvent,
  type LiveMode,
} from "../../lib/live-events.ts";
import type { WorkflowEventsPage, WorkflowStatus } from "../../lib/types.ts";
import { event } from "./agent-fixtures.ts";
import { drive, fakeScheduler, flush, frame, sseResponse } from "./fake-timers.ts";

function page(sequences: number[], status: WorkflowStatus = "running"): WorkflowEventsPage {
  return {
    events: sequences.map((s) => event(s, "task.status", { status: "running" }, "t1")),
    next_after: sequences.length ? Math.max(...sequences) : 0,
    workflow_status: status,
  };
}

/** A fetchPage that answers from a script and records each `after`. */
function scripted(pages: Array<WorkflowEventsPage | Error>) {
  const afters: number[] = [];
  return {
    afters,
    fetchPage: async (after: number) => {
      afters.push(after);
      const next = pages.shift();
      if (!next) throw new Error("no more pages");
      if (next instanceof Error) throw next;
      // An empty page keeps the cursor where it was.
      return next.events.length ? next : { ...next, next_after: after };
    },
  };
}

describe("polling fallback", () => {
  it("polls every 1.5 s with the cursor and stops once the workflow is terminal", async () => {
    const scheduler = fakeScheduler();
    const script = scripted([page([1, 2]), page([]), page([3], "completed"), page([], "completed")]);
    const seen: number[] = [];
    const result = await drive(
      pollWorkflowEvents({
        fetchPage: script.fetchPage,
        after: 0,
        onEvents: (events) => seen.push(...events.map((e) => e.sequence)),
        scheduler,
      }),
      scheduler,
    );
    assert.equal(result.reason, "terminal");
    assert.equal(result.status, "completed");
    assert.deepEqual(script.afters, [0, 2, 2, 3]);
    assert.deepEqual(seen, [1, 2, 3]);
    // The terminal page with events is followed immediately (no delay) by a final empty fetch.
    assert.deepEqual(scheduler.delays, [1500, 1500]);
    assert.equal(result.after, 3);
  });

  it("keeps polling through retryable errors and stops on a non-retryable one", async () => {
    const scheduler = fakeScheduler();
    const script = scripted([
      new ApiError(503, "unavailable", "Down"),
      page([1]),
      new ApiError(404, "not_found", "Gone"),
    ]);
    const result = await drive(
      pollWorkflowEvents({ fetchPage: script.fetchPage, after: 0, onEvents: () => undefined, scheduler }),
      scheduler,
    );
    assert.equal(result.reason, "failed");
    assert.ok(result.error instanceof ApiError && result.error.status === 404);
    assert.deepEqual(script.afters, [0, 0, 1]);
  });

  it("gives up after repeated retryable errors", async () => {
    const scheduler = fakeScheduler();
    const offline = () => new ApiError(0, "network_error", "Offline");
    const script = scripted([offline(), offline(), offline()]);
    const result = await drive(
      pollWorkflowEvents({
        fetchPage: script.fetchPage,
        after: 5,
        onEvents: () => undefined,
        maxErrors: 3,
        scheduler,
      }),
      scheduler,
    );
    assert.equal(result.reason, "failed");
    assert.equal(script.afters.length, 3);
  });

  it("stops when aborted while waiting", async () => {
    const scheduler = fakeScheduler();
    const controller = new AbortController();
    const script = scripted([page([1]), page([2])]);
    const done = pollWorkflowEvents({
      fetchPage: script.fetchPage,
      after: 0,
      onEvents: () => undefined,
      signal: controller.signal,
      scheduler,
    });
    await flush();
    assert.deepEqual(scheduler.pending(), [1500]);
    controller.abort();
    const result = await done;
    assert.equal(result.reason, "aborted");
    assert.deepEqual(script.afters, [0]);
    assert.deepEqual(scheduler.pending(), []);
  });
});

describe("followWorkflowEvents", () => {
  it("uses the stream and does not poll when the stream reaches a terminal status", async () => {
    const scheduler = fakeScheduler();
    const modes: LiveMode[] = [];
    const seen: number[] = [];
    let polled = false;
    const result = await drive(
      followWorkflowEvents({
        openStream: async () =>
          sseResponse([
            ": ping\n\n",
            frame(1, "task.status"),
            frame(2, "workflow.status", { status: "failed" }),
          ]),
        fetchEvents: async () => {
          polled = true;
          return page([]);
        },
        onEvents: (events) => seen.push(...events.map((e) => e.sequence)),
        onMode: (m) => modes.push(m),
        after: 0,
        streamSupported: true,
        scheduler,
      }),
      scheduler,
    );
    assert.deepEqual(result, { reason: "terminal", transport: "stream" });
    assert.deepEqual(seen, [1, 2]);
    assert.equal(polled, false);
    assert.deepEqual(modes, ["connecting", "streaming", "ended"]);
  });

  it("falls back to polling from the last streamed sequence when the stream fails", async () => {
    const scheduler = fakeScheduler();
    const modes: LiveMode[] = [];
    let opens = 0;
    const script = scripted([page([4], "completed"), page([], "completed")]);
    const result = await drive(
      followWorkflowEvents({
        openStream: async () => {
          opens += 1;
          if (opens === 1) return sseResponse([frame(3, "task.status")]);
          throw new ApiError(502, "bad_gateway", "Proxy error");
        },
        fetchEvents: script.fetchPage,
        onEvents: () => undefined,
        onMode: (m) => modes.push(m),
        after: 2,
        streamSupported: true,
        scheduler,
        stream: { maxAttempts: 2 },
      }),
      scheduler,
    );
    assert.equal(result.reason, "terminal");
    assert.equal(result.transport, "polling");
    assert.equal(opens, 4, "first connection, a free reconnect after the drop, then 2 counted retries");
    assert.deepEqual(script.afters, [3, 4]);
    assert.ok(modes.includes("reconnecting"));
    assert.equal(modes.at(-1), "ended");
  });

  it("polls straight away when the response is not an event stream (buffering or no support)", async () => {
    const scheduler = fakeScheduler();
    const script = scripted([page([], "completed")]);
    const result = await drive(
      followWorkflowEvents({
        openStream: async () => new Response("{}", { headers: { "Content-Type": "application/json" } }),
        fetchEvents: script.fetchPage,
        onEvents: () => undefined,
        after: 0,
        streamSupported: true,
        scheduler,
      }),
      scheduler,
    );
    assert.deepEqual(result, { reason: "terminal", transport: "polling" });
    assert.deepEqual(script.afters, [0]);
  });

  it("skips the stream when fetch streaming is unsupported", async () => {
    const scheduler = fakeScheduler();
    let opened = false;
    const script = scripted([page([1], "cancelled"), page([], "cancelled")]);
    const result = await drive(
      followWorkflowEvents({
        openStream: async () => {
          opened = true;
          return sseResponse([]);
        },
        fetchEvents: script.fetchPage,
        onEvents: () => undefined,
        after: 0,
        streamSupported: false,
        scheduler,
      }),
      scheduler,
    );
    assert.equal(opened, false);
    assert.equal(result.reason, "terminal");
  });

  it("reports an error when polling cannot continue", async () => {
    const scheduler = fakeScheduler();
    const modes: LiveMode[] = [];
    const result = await followWorkflowEvents({
      openStream: async () => sseResponse([]),
      fetchEvents: async () => {
        throw new ApiError(403, "forbidden", "No");
      },
      onEvents: () => undefined,
      onMode: (m) => modes.push(m),
      after: 0,
      streamSupported: false,
      scheduler,
    });
    assert.equal(result.reason, "failed");
    assert.deepEqual(modes, ["polling", "error"]);
  });
});

describe("event validation", () => {
  it("accepts contract events and rejects malformed ones", () => {
    assert.equal(toWorkflowEvent({ sequence: "1", type: "task.status" }), null);
    assert.equal(toWorkflowEvent({ sequence: 1, type: "task.deleted" }), null);
    assert.deepEqual(toWorkflowEvent({ sequence: 1, type: "message", payload: [] }), {
      sequence: 1,
      type: "message",
      task_id: null,
      agent_name: null,
      payload: {},
      created_at: "",
    });
    assert.equal(parseWorkflowFrame({ id: "1", event: "message", data: "not json" }), null);
  });

  it("classifies retryable errors", () => {
    assert.equal(isRetryableError(new ApiError(0, "network_error", "")), true);
    assert.equal(isRetryableError(new ApiError(0, "aborted", "")), false);
    assert.equal(isRetryableError(new ApiError(503, "x", "")), true);
    assert.equal(isRetryableError(new ApiError(429, "x", "")), true);
    assert.equal(isRetryableError(new ApiError(401, "session_expired", "")), false);
    assert.equal(isRetryableError(new TypeError("stream broke")), true);
  });
});
