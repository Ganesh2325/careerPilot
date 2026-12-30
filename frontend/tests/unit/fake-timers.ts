// A manual scheduler for reconnect and polling delays, plus helpers to drive async loops.
import type { Scheduler } from "../../lib/sse.ts";

interface Timer {
  id: number;
  ms: number;
  callback: () => void;
}

export interface FakeScheduler extends Scheduler {
  /** Every delay ever scheduled, in order. */
  readonly delays: number[];
  pending(): number[];
  /** Fire the earliest-scheduled pending timer with the smallest delay. Returns its delay. */
  fireNext(): number | null;
}

export function fakeScheduler(): FakeScheduler {
  const timers = new Map<number, Timer>();
  const delays: number[] = [];
  let nextId = 1;
  return {
    delays,
    setTimeout(callback, ms) {
      const id = nextId++;
      timers.set(id, { id, ms, callback });
      delays.push(ms);
      return id;
    },
    clearTimeout(handle) {
      timers.delete(handle as number);
    },
    pending: () => [...timers.values()].map((t) => t.ms),
    fireNext() {
      const sorted = [...timers.values()].sort((a, b) => a.ms - b.ms || a.id - b.id);
      const timer = sorted[0];
      if (!timer) return null;
      timers.delete(timer.id);
      timer.callback();
      return timer.ms;
    },
  };
}

/** Let pending promise callbacks and stream reads run. */
export async function flush(rounds = 8): Promise<void> {
  for (let i = 0; i < rounds; i += 1) await new Promise<void>((resolve) => setImmediate(resolve));
}

/** Run `promise` to completion, firing fake timers whenever nothing else can make progress. */
export async function drive<T>(promise: Promise<T>, scheduler: FakeScheduler, maxTimers = 100): Promise<T> {
  let settled = false;
  const tracked = promise.finally(() => {
    settled = true;
  });
  for (let i = 0; i < maxTimers; i += 1) {
    await flush();
    if (settled) return tracked;
    if (scheduler.fireNext() === null) {
      await flush();
      if (settled) return tracked;
      throw new Error("drive(): no pending timers and the promise has not settled");
    }
  }
  throw new Error("drive(): too many timers");
}

const encoder = new TextEncoder();

/** A text/event-stream Response from chunks (strings or raw bytes). `hold` keeps it open. */
export function sseResponse(
  chunks: ReadonlyArray<string | Uint8Array>,
  options: { hold?: boolean; contentType?: string; status?: number } = {},
): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks)
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      if (!options.hold) controller.close();
    },
  });
  return new Response(body, {
    status: options.status ?? 200,
    headers: { "Content-Type": options.contentType ?? "text/event-stream" },
  });
}

export function frame(
  sequence: number,
  type: string,
  payload: Record<string, unknown> = {},
  taskId: string | null = null,
): string {
  const event = {
    sequence,
    type,
    task_id: taskId,
    agent_name: null,
    payload,
    created_at: "2026-03-10T12:00:00Z",
  };
  return `id: ${sequence}\nevent: ${type}\ndata: ${JSON.stringify(event)}\n\n`;
}
