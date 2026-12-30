// Server-sent events over fetch. EventSource cannot send an Authorization header, and the
// access token lives only in memory, so the stream is opened with fetch (through the API
// client) and parsed here. Parsing follows the WHATWG "event stream interpretation" rules:
// LF, CRLF and CR line endings; multi-line `data:`; `id:`; `event:`; `retry:`; `:` comments.

export interface SseMessage {
  /** The last event ID after this message (the `id:` field, carried over from earlier frames). */
  id: string | null;
  /** The `event:` field, "message" when absent. */
  event: string;
  /** `data:` lines joined with "\n". */
  data: string;
}

export interface SseHandlers {
  onMessage(message: SseMessage): void;
  /** Comment lines (": ping" heartbeats), without the leading colon. */
  onComment?(text: string): void;
  onRetry?(ms: number): void;
}

export interface SseParser {
  /** Feed decoded text. Chunks may split lines (and CRLF pairs) anywhere. */
  push(text: string): void;
  /** End of stream: a trailing incomplete event is discarded, as the spec requires. */
  end(): void;
  readonly lastEventId: string | null;
}

export function createSseParser(handlers: SseHandlers, initialLastEventId: string | null = null): SseParser {
  let buffer = "";
  let started = false;
  let data: string[] = [];
  let eventType = "";
  let lastEventId = initialLastEventId ?? "";

  function dispatch(): void {
    if (data.length === 0) {
      eventType = "";
      return;
    }
    const message: SseMessage = {
      id: lastEventId || null,
      event: eventType || "message",
      data: data.join("\n"),
    };
    data = [];
    eventType = "";
    handlers.onMessage(message);
  }

  function line(text: string): void {
    if (text === "") {
      dispatch();
      return;
    }
    if (text.startsWith(":")) {
      handlers.onComment?.(text.slice(1).trimStart());
      return;
    }
    const colon = text.indexOf(":");
    const field = colon === -1 ? text : text.slice(0, colon);
    let value = colon === -1 ? "" : text.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    switch (field) {
      case "data":
        data.push(value);
        break;
      case "event":
        eventType = value;
        break;
      case "id":
        if (!value.includes("\u0000")) lastEventId = value;
        break;
      case "retry":
        if (/^\d+$/.test(value)) handlers.onRetry?.(Number(value));
        break;
      default:
        // Unknown fields are ignored.
        break;
    }
  }

  // A CR that ended the previous chunk may be the first half of a CRLF pair.
  let skipLeadingLf = false;

  function process(): void {
    let pos = 0;
    for (;;) {
      const lf = buffer.indexOf("\n", pos);
      const cr = buffer.indexOf("\r", pos);
      let end: number;
      let next: number;
      if (cr !== -1 && (lf === -1 || cr < lf)) {
        end = cr;
        if (cr === buffer.length - 1) {
          next = cr + 1;
          skipLeadingLf = true;
        } else {
          next = buffer.charAt(cr + 1) === "\n" ? cr + 2 : cr + 1;
        }
      } else if (lf !== -1) {
        end = lf;
        next = lf + 1;
      } else {
        break;
      }
      line(buffer.slice(pos, end));
      pos = next;
    }
    buffer = buffer.slice(pos);
  }

  return {
    push(text) {
      if (!text) return;
      if (!started) {
        started = true;
        if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
      }
      if (skipLeadingLf) {
        skipLeadingLf = false;
        if (text.startsWith("\n")) text = text.slice(1);
      }
      buffer += text;
      process();
    },
    end() {
      // Whatever is left is an incomplete line or event; both are dropped.
      buffer = "";
      data = [];
      eventType = "";
    },
    get lastEventId() {
      return lastEventId || null;
    },
  };
}

/**
 * Read a fetch body into the parser. TextDecoder in streaming mode keeps a multi-byte UTF-8
 * character that is split across chunks until its last byte arrives. Aborting `signal`
 * cancels the reader and resolves.
 */
export async function readEventStream(
  body: ReadableStream<Uint8Array>,
  parser: SseParser,
  signal?: AbortSignal,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8");
  const cancel = () => {
    reader.cancel().catch(() => undefined);
  };
  if (signal?.aborted) {
    cancel();
    return;
  }
  signal?.addEventListener("abort", cancel, { once: true });
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parser.push(decoder.decode(value, { stream: true }));
      if (signal?.aborted) break;
    }
    parser.push(decoder.decode());
    parser.end();
  } finally {
    signal?.removeEventListener("abort", cancel);
    reader.releaseLock();
  }
}

// ----------------------------------------------------------------------------- timers

/** Injected timers so reconnect and polling delays can be driven by tests. */
export interface Scheduler {
  setTimeout(callback: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
}

export const realScheduler: Scheduler = {
  setTimeout: (callback, ms) => globalThis.setTimeout(callback, ms),
  clearTimeout: (handle) => globalThis.clearTimeout(handle as ReturnType<typeof globalThis.setTimeout>),
};

/** Resolves after `ms`, or as soon as `signal` aborts (callers check `signal.aborted`). */
export function sleep(ms: number, scheduler: Scheduler, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal?.aborted) {
      resolve();
      return;
    }
    const done = () => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    };
    const handle = scheduler.setTimeout(done, ms);
    function onAbort() {
      scheduler.clearTimeout(handle);
      done();
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/** 1 s, 2 s, 4 s, 8 s, 16 s... capped at `max`. `attempt` starts at 1. */
export function backoffDelay(attempt: number, base = 1000, max = 16_000): number {
  return Math.min(max, base * 2 ** Math.max(0, attempt - 1));
}

// ----------------------------------------------------------------------------- reconnecting stream

export type StreamEndReason =
  /** `shouldStop` returned true (for workflows: a terminal status arrived). */
  | "stopped"
  | "aborted"
  /** No usable stream: no body, wrong content type, or nothing arrived (a buffering proxy). */
  | "unsupported"
  /** A non-retryable error, or the reconnect attempts ran out. */
  | "failed";

export interface StreamResult {
  reason: StreamEndReason;
  lastEventId: string | null;
  error?: unknown;
}

export interface EventStreamOptions<T> {
  /** Open one connection. Must send `Last-Event-ID` when `lastEventId` is set. */
  open(lastEventId: string | null, signal: AbortSignal): Promise<Response>;
  /** Turn a frame into a typed event; return null to ignore it. */
  parse(message: SseMessage): T | null;
  onEvent(event: T): void;
  shouldStop?(event: T): boolean;
  /** Called when a connection delivers its first frame (event or heartbeat). */
  onLive?(): void;
  /** Called before waiting to reconnect. */
  onReconnect?(attempt: number, delayMs: number): void;
  isRetryable?(error: unknown): boolean;
  signal?: AbortSignal;
  lastEventId?: string | null;
  /** Consecutive failed reconnects before giving up. Default 5. */
  maxAttempts?: number;
  baseDelayMs?: number;
  maxDelayMs?: number;
  /** No frame at all on the first connection within this time means the stream is buffered. */
  firstFrameTimeoutMs?: number;
  /** No frame (not even a heartbeat) for this long drops the connection and reconnects. */
  idleTimeoutMs?: number;
  scheduler?: Scheduler;
}

export const STREAM_DEFAULTS = {
  maxAttempts: 5,
  baseDelayMs: 1000,
  maxDelayMs: 16_000,
  firstFrameTimeoutMs: 10_000,
  idleTimeoutMs: 45_000,
} as const;

function isEventStream(response: Response): boolean {
  return (response.headers.get("content-type") ?? "").toLowerCase().includes("text/event-stream");
}

/**
 * Follow an event stream across disconnects. Reconnects with the last seen id
 * (exponential backoff, at most `maxAttempts` consecutive failures), stops when
 * `shouldStop` says so, and resolves instead of throwing.
 */
export async function connectEventStream<T>(options: EventStreamOptions<T>): Promise<StreamResult> {
  const scheduler = options.scheduler ?? realScheduler;
  const maxAttempts = options.maxAttempts ?? STREAM_DEFAULTS.maxAttempts;
  const baseDelay = options.baseDelayMs ?? STREAM_DEFAULTS.baseDelayMs;
  const maxDelay = options.maxDelayMs ?? STREAM_DEFAULTS.maxDelayMs;
  const firstFrameTimeout = options.firstFrameTimeoutMs ?? STREAM_DEFAULTS.firstFrameTimeoutMs;
  const idleTimeout = options.idleTimeoutMs ?? STREAM_DEFAULTS.idleTimeoutMs;
  const isRetryable = options.isRetryable ?? (() => true);
  const outer = options.signal;
  let lastEventId = options.lastEventId ?? null;
  let failures = 0;
  let everReceived = false;
  let lastError: unknown = undefined;

  const result = (reason: StreamEndReason, error?: unknown): StreamResult =>
    error === undefined ? { reason, lastEventId } : { reason, lastEventId, error };

  while (!outer?.aborted) {
    const connection = new AbortController();
    const abortConnection = () => connection.abort();
    outer?.addEventListener("abort", abortConnection, { once: true });
    let gotFrame = false;
    let stop = false;
    let stalled = false;
    let watchdog: unknown = null;

    const arm = (ms: number) => {
      if (watchdog !== null) scheduler.clearTimeout(watchdog);
      watchdog = scheduler.setTimeout(() => {
        stalled = true;
        connection.abort();
      }, ms);
    };
    const frame = () => {
      if (!gotFrame) {
        gotFrame = true;
        everReceived = true;
        failures = 0;
        options.onLive?.();
      }
      arm(idleTimeout);
    };

    try {
      const response = await options.open(lastEventId, connection.signal);
      if (!response.body || !isEventStream(response)) {
        response.body?.cancel().catch(() => undefined);
        return result("unsupported");
      }
      arm(firstFrameTimeout);
      const parser = createSseParser(
        {
          onMessage(message) {
            if (stop) return;
            frame();
            if (message.id) lastEventId = message.id;
            const event = options.parse(message);
            if (event === null) return;
            options.onEvent(event);
            if (options.shouldStop?.(event)) {
              stop = true;
              connection.abort();
            }
          },
          onComment: frame,
        },
        lastEventId,
      );
      await readEventStream(response.body, parser, connection.signal);
    } catch (error) {
      if (outer?.aborted) return result("aborted");
      if (!stop && !stalled) {
        if (!isRetryable(error)) return result("failed", error);
        lastError = error;
      }
    } finally {
      if (watchdog !== null) scheduler.clearTimeout(watchdog);
      outer?.removeEventListener("abort", abortConnection);
    }

    if (stop) return result("stopped");
    if (outer?.aborted) return result("aborted");
    if (stalled && !everReceived) return result("unsupported");
    if (!gotFrame) failures += 1;
    if (failures > maxAttempts) return result("failed", lastError);
    const delay = backoffDelay(Math.max(1, failures), baseDelay, maxDelay);
    options.onReconnect?.(failures, delay);
    await sleep(delay, scheduler, outer);
  }
  return result("aborted");
}
