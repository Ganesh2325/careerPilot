import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import { openWorkflowStream } from "../../lib/api/agent.ts";
import { ApiError } from "../../lib/api/errors.ts";
import { setApiClient } from "../../lib/api/instance.ts";
import {
  backoffDelay,
  connectEventStream,
  createSseParser,
  readEventStream,
  type SseMessage,
} from "../../lib/sse.ts";
import { drive, fakeScheduler, flush, frame, sseResponse } from "./fake-timers.ts";
import { errorBody, json, makeClient, mockFetch, USER } from "./helpers.ts";

function collect(initialId: string | null = null) {
  const messages: SseMessage[] = [];
  const comments: string[] = [];
  const retries: number[] = [];
  const parser = createSseParser(
    {
      onMessage: (m) => messages.push(m),
      onComment: (c) => comments.push(c),
      onRetry: (ms) => retries.push(ms),
    },
    initialId,
  );
  return { parser, messages, comments, retries };
}

describe("SSE parser", () => {
  it("parses id, event and data, and joins multi-line data with newlines", () => {
    const { parser, messages } = collect();
    parser.push('id: 7\nevent: task.status\ndata: {"a":\ndata: 1}\n\n');
    assert.deepEqual(messages, [{ id: "7", event: "task.status", data: '{"a":\n1}' }]);
    assert.equal(parser.lastEventId, "7");
  });

  it("gives the same result when every character arrives in its own chunk", () => {
    const text = "id: 1\r\nevent: message\r\ndata: one\r\n\r\n: ping\r\nid: 2\rdata: two\r\r";
    const whole = collect();
    whole.parser.push(text);
    const split = collect();
    for (const ch of text) split.parser.push(ch);
    assert.deepEqual(split.messages, whole.messages);
    assert.deepEqual(whole.messages, [
      { id: "1", event: "message", data: "one" },
      { id: "2", event: "message", data: "two" },
    ]);
    assert.deepEqual(split.comments, ["ping"]);
  });

  it("handles a CRLF split between chunks as one line ending", () => {
    const { parser, messages } = collect();
    parser.push("data: a\r");
    parser.push("\ndata: b\r");
    parser.push("\n\r");
    parser.push("\n");
    assert.deepEqual(messages, [{ id: null, event: "message", data: "a\nb" }]);
  });

  it("treats comments as heartbeats and never as events", () => {
    const { parser, messages, comments } = collect();
    parser.push(": ping\n\n:\n\n");
    assert.deepEqual(messages, []);
    assert.deepEqual(comments, ["ping", ""]);
  });

  it("carries the last id across events and keeps the initial one until a new id arrives", () => {
    const { parser, messages } = collect("41");
    parser.push("data: x\n\nid: 42\ndata: y\n\ndata: z\n\n");
    assert.deepEqual(
      messages.map((m) => m.id),
      ["41", "42", "42"],
    );
  });

  it("ignores events without data, ids with NUL, unknown fields, and reads retry", () => {
    const { parser, messages, retries } = collect();
    parser.push("event: lonely\n\nid: a\u0000b\nfoo: bar\nretry: 2500\nretry: soon\ndata\n\n");
    assert.deepEqual(messages, [{ id: null, event: "message", data: "" }]);
    assert.deepEqual(retries, [2500]);
  });

  it("strips one leading space only, and a leading BOM", () => {
    const { parser, messages } = collect();
    parser.push("\uFEFFdata:  two spaces\ndata:none\n\n");
    assert.deepEqual(messages, [{ id: null, event: "message", data: " two spaces\nnone" }]);
  });

  it("drops an incomplete trailing event at the end of the stream", () => {
    const { parser, messages } = collect();
    parser.push("data: complete\n\ndata: partial");
    parser.end();
    assert.deepEqual(
      messages.map((m) => m.data),
      ["complete"],
    );
  });
});

describe("readEventStream", () => {
  it("decodes UTF-8 characters split across chunks", async () => {
    const text = 'data: {"t":"héllo — ✓ 😀"}\n\n';
    const bytes = new TextEncoder().encode(text);
    const chunks = Array.from(bytes, (b) => new Uint8Array([b]));
    const { parser, messages } = collect();
    await readEventStream(sseResponse(chunks).body as ReadableStream<Uint8Array>, parser);
    assert.deepEqual(messages, [{ id: null, event: "message", data: '{"t":"héllo — ✓ 😀"}' }]);
  });

  it("returns when the signal aborts a stream that stays open", async () => {
    const controller = new AbortController();
    const { parser, messages } = collect();
    const done = readEventStream(
      sseResponse(["data: first\n\n"], { hold: true }).body as ReadableStream<Uint8Array>,
      parser,
      controller.signal,
    );
    await flush();
    controller.abort();
    await done;
    assert.deepEqual(
      messages.map((m) => m.data),
      ["first"],
    );
  });
});

describe("connectEventStream", () => {
  const parse = (m: SseMessage) =>
    JSON.parse(m.data) as { sequence: number; type: string; payload: { status?: string } };
  const terminal = (e: ReturnType<typeof parse>) =>
    e.type === "workflow.status" && e.payload.status === "completed";

  it("reconnects with the last event id after the stream drops, then stops on a terminal event", async () => {
    const scheduler = fakeScheduler();
    const opened: Array<string | null> = [];
    const responses = [
      sseResponse([frame(1, "task.status"), frame(2, "task.status")]),
      sseResponse([
        frame(3, "workflow.status", { status: "completed" }),
        frame(4, "task.status"), // after the terminal event: never delivered
      ]),
    ];
    const seen: number[] = [];
    const result = await drive(
      connectEventStream({
        open: async (lastEventId) => {
          opened.push(lastEventId);
          const next = responses.shift();
          if (!next) throw new Error("unexpected reconnect");
          return next;
        },
        parse,
        onEvent: (e) => seen.push(e.sequence),
        shouldStop: terminal,
        scheduler,
      }),
      scheduler,
    );
    assert.equal(result.reason, "stopped");
    assert.deepEqual(opened, [null, "2"]);
    assert.deepEqual(seen, [1, 2, 3]);
    assert.equal(result.lastEventId, "3");
  });

  it("backs off exponentially and gives up after 5 failed reconnects", async () => {
    const scheduler = fakeScheduler();
    let opens = 0;
    const result = await drive(
      connectEventStream({
        open: async () => {
          opens += 1;
          throw new ApiError(0, "network_error", "offline");
        },
        parse,
        onEvent: () => undefined,
        scheduler,
      }),
      scheduler,
    );
    assert.equal(result.reason, "failed");
    assert.equal(opens, 6, "first connection plus 5 reconnects");
    assert.deepEqual(scheduler.delays, [1000, 2000, 4000, 8000, 16000]);
    assert.ok(result.error instanceof ApiError);
  });

  it("does not retry a non-retryable error", async () => {
    const scheduler = fakeScheduler();
    const result = await connectEventStream({
      open: async () => {
        throw new ApiError(404, "not_found", "Not found.");
      },
      parse,
      onEvent: () => undefined,
      isRetryable: (e) => !(e instanceof ApiError && e.status === 404),
      scheduler,
    });
    assert.equal(result.reason, "failed");
    assert.deepEqual(scheduler.delays, []);
  });

  it("reports unsupported for a non-stream response", async () => {
    const result = await connectEventStream({
      open: async () => json(200, { events: [] }),
      parse,
      onEvent: () => undefined,
      scheduler: fakeScheduler(),
    });
    assert.equal(result.reason, "unsupported");
  });

  it("reports unsupported when the first connection never delivers a frame (buffering proxy)", async () => {
    const scheduler = fakeScheduler();
    const result = await drive(
      connectEventStream({
        open: async () => sseResponse([], { hold: true }),
        parse,
        onEvent: () => undefined,
        firstFrameTimeoutMs: 5000,
        scheduler,
      }),
      scheduler,
    );
    assert.equal(result.reason, "unsupported");
    assert.deepEqual(scheduler.delays, [5000]);
  });

  it("stops and resolves when the caller aborts", async () => {
    const controller = new AbortController();
    const scheduler = fakeScheduler();
    const seen: number[] = [];
    const done = connectEventStream({
      open: async () => sseResponse([": ping\n\n", frame(1, "task.status")], { hold: true }),
      parse,
      onEvent: (e) => seen.push(e.sequence),
      signal: controller.signal,
      scheduler,
    });
    await flush();
    controller.abort();
    const result = await done;
    assert.equal(result.reason, "aborted");
    assert.deepEqual(seen, [1]);
    assert.deepEqual(scheduler.pending(), [], "no timers left behind");
  });

  it("computes capped exponential delays", () => {
    assert.deepEqual(
      [1, 2, 3, 4, 5, 6].map((n) => backoffDelay(n)),
      [1000, 2000, 4000, 8000, 16000, 16000],
    );
  });
});

describe("openWorkflowStream through the API client", () => {
  afterEach(() => setApiClient(null));

  it("sends the bearer token, Accept and Last-Event-ID, and refreshes once on 401", async () => {
    const mock = mockFetch({
      "GET /agent/workflows/w1/stream/": [
        () => errorBody(401, "token_expired", "Expired"),
        () => sseResponse([frame(5, "task.status")]),
      ],
      "POST /auth/refresh/": () => json(200, { access: "new-token", user: USER }),
    });
    const { client, store } = makeClient(mock.fetch);
    store.setSession("old-token", USER);
    setApiClient(client);
    const response = await openWorkflowStream("w1", { lastEventId: "4" });
    assert.equal(response.headers.get("content-type"), "text/event-stream");
    const [first, refresh, retry] = mock.calls;
    assert.equal(first?.headers.get("Authorization"), "Bearer old-token");
    assert.equal(refresh?.url, "/api/v1/auth/refresh/");
    assert.equal(retry?.headers.get("Authorization"), "Bearer new-token");
    assert.equal(retry?.headers.get("Accept"), "text/event-stream");
    assert.equal(retry?.headers.get("Last-Event-ID"), "4");
    assert.equal(retry?.url, "/api/v1/agent/workflows/w1/stream/?after=4");
    await response.body?.cancel();
  });

  it("omits Last-Event-ID on the first connection", async () => {
    const mock = mockFetch({ "GET /agent/workflows/w1/stream/": () => sseResponse([]) });
    const { client } = makeClient(mock.fetch);
    setApiClient(client);
    await openWorkflowStream("w1", { lastEventId: null });
    assert.equal(mock.calls[0]?.headers.get("Last-Event-ID"), null);
    assert.equal(mock.calls[0]?.url, "/api/v1/agent/workflows/w1/stream/");
  });
});
