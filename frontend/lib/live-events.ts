// Live workflow events: the fetch-based SSE stream first, then polling `events/?after=` every
// 1.5 s when streaming is unsupported, buffered by a proxy, or keeps failing.
import { isApiError } from "./api/errors.ts";
import { connectEventStream, realScheduler, sleep, type Scheduler, type SseMessage } from "./sse.ts";
import {
  WORKFLOW_EVENT_TYPES,
  type WorkflowEvent,
  type WorkflowEventsPage,
  type WorkflowStatus,
} from "./types.ts";
import { isWorkflowTerminal } from "./workflow-state.ts";

export const POLL_INTERVAL_MS = 1500;

export type LiveMode = "connecting" | "streaming" | "polling" | "reconnecting" | "ended" | "error";

/** Network errors, timeouts, rate limits and 5xx can succeed on a later try; other 4xx cannot. */
export function isRetryableError(error: unknown): boolean {
  if (!isApiError(error)) return true;
  if (error.code === "aborted") return false;
  if (error.status === 0) return true;
  return error.status === 408 || error.status === 429 || error.status >= 500;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Validate a decoded event; anything that does not match the contract is dropped. */
export function toWorkflowEvent(value: unknown): WorkflowEvent | null {
  if (!isRecord(value)) return null;
  const { sequence, type, task_id, agent_name, payload, created_at } = value;
  if (typeof sequence !== "number" || !Number.isFinite(sequence)) return null;
  if (typeof type !== "string" || !(WORKFLOW_EVENT_TYPES as readonly string[]).includes(type)) return null;
  return {
    sequence,
    type: type as WorkflowEvent["type"],
    task_id: typeof task_id === "string" ? task_id : null,
    agent_name: typeof agent_name === "string" ? agent_name : null,
    payload: isRecord(payload) ? payload : {},
    created_at: typeof created_at === "string" ? created_at : "",
  };
}

/** SSE frame -> WorkflowEvent. The JSON in `data` is authoritative; the `event:` name is not needed. */
export function parseWorkflowFrame(message: SseMessage): WorkflowEvent | null {
  try {
    return toWorkflowEvent(JSON.parse(message.data));
  } catch {
    return null;
  }
}

export function terminalStatusOf(event: WorkflowEvent): WorkflowStatus | null {
  if (event.type !== "workflow.status") return null;
  const status = event.payload.status;
  return typeof status === "string" && isWorkflowTerminal(status as WorkflowStatus)
    ? (status as WorkflowStatus)
    : null;
}

export interface PollOptions {
  fetchPage(after: number, signal: AbortSignal | undefined): Promise<WorkflowEventsPage>;
  after: number;
  onEvents(events: WorkflowEvent[], page: WorkflowEventsPage): void;
  intervalMs?: number;
  /** Consecutive retryable errors before giving up. */
  maxErrors?: number;
  signal?: AbortSignal;
  scheduler?: Scheduler;
}

export interface PollResult {
  reason: "terminal" | "aborted" | "failed";
  after: number;
  status?: WorkflowStatus;
  error?: unknown;
}

/**
 * Poll `events/?after=` until the workflow is terminal. A terminal page that still carried
 * events is followed by one immediate fetch so no trailing events are missed.
 */
export async function pollWorkflowEvents(options: PollOptions): Promise<PollResult> {
  const scheduler = options.scheduler ?? realScheduler;
  const interval = options.intervalMs ?? POLL_INTERVAL_MS;
  const maxErrors = options.maxErrors ?? 5;
  const signal = options.signal;
  let after = options.after;
  let errors = 0;
  while (!signal?.aborted) {
    let delay = interval;
    try {
      const page = await options.fetchPage(after, signal);
      if (signal?.aborted) break;
      errors = 0;
      if (page.events.length) options.onEvents(page.events, page);
      const highest = page.events.reduce((max, e) => Math.max(max, e.sequence), after);
      after = Math.max(highest, typeof page.next_after === "number" ? page.next_after : after);
      if (isWorkflowTerminal(page.workflow_status)) {
        if (page.events.length === 0) return { reason: "terminal", after, status: page.workflow_status };
        delay = 0;
      }
    } catch (error) {
      if (signal?.aborted) break;
      if (!isRetryableError(error)) return { reason: "failed", after, error };
      errors += 1;
      if (errors >= maxErrors) return { reason: "failed", after, error };
    }
    if (delay > 0) await sleep(delay, scheduler, signal);
  }
  return { reason: "aborted", after };
}

export interface FollowOptions {
  openStream(lastEventId: string | null, signal: AbortSignal): Promise<Response>;
  fetchEvents(after: number, signal: AbortSignal | undefined): Promise<WorkflowEventsPage>;
  onEvents(events: WorkflowEvent[]): void;
  onMode?(mode: LiveMode): void;
  /** Highest sequence already applied; replay starts after it. */
  after: number;
  /** False when fetch streaming (ReadableStream bodies) is unavailable: poll from the start. */
  streamSupported: boolean;
  signal?: AbortSignal;
  scheduler?: Scheduler;
  pollIntervalMs?: number;
  stream?: {
    maxAttempts?: number;
    baseDelayMs?: number;
    firstFrameTimeoutMs?: number;
    idleTimeoutMs?: number;
  };
}

export interface FollowResult {
  reason: "terminal" | "aborted" | "failed";
  transport: "stream" | "polling";
  error?: unknown;
}

/** Stream first; fall back to polling from the last applied sequence. Never throws. */
export async function followWorkflowEvents(options: FollowOptions): Promise<FollowResult> {
  let after = options.after;
  const track = (events: WorkflowEvent[]) => {
    for (const event of events) after = Math.max(after, event.sequence);
    options.onEvents(events);
  };

  if (options.streamSupported) {
    options.onMode?.("connecting");
    const streamed = await connectEventStream<WorkflowEvent>({
      open: options.openStream,
      parse: parseWorkflowFrame,
      onEvent: (event) => track([event]),
      shouldStop: (event) => terminalStatusOf(event) !== null,
      onLive: () => options.onMode?.("streaming"),
      onReconnect: () => options.onMode?.("reconnecting"),
      isRetryable: isRetryableError,
      lastEventId: after > 0 ? String(after) : null,
      signal: options.signal,
      scheduler: options.scheduler,
      ...options.stream,
    });
    if (streamed.reason === "stopped") {
      options.onMode?.("ended");
      return { reason: "terminal", transport: "stream" };
    }
    if (streamed.reason === "aborted") return { reason: "aborted", transport: "stream" };
  }

  options.onMode?.("polling");
  const polled = await pollWorkflowEvents({
    fetchPage: options.fetchEvents,
    after,
    onEvents: track,
    intervalMs: options.pollIntervalMs,
    signal: options.signal,
    scheduler: options.scheduler,
  });
  if (polled.reason === "terminal") options.onMode?.("ended");
  if (polled.reason === "failed") options.onMode?.("error");
  return polled.error === undefined
    ? { reason: polled.reason, transport: "polling" }
    : { reason: polled.reason, transport: "polling", error: polled.error };
}
