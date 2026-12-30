// Test doubles for fetch. No network access is used by any test.
import {
  createApiClient,
  type ApiClient,
  type ApiClientOptions,
  type FetchLike,
} from "../../lib/api/client.ts";
import { createTokenStore, type TokenStore } from "../../lib/api/token-store.ts";
import type { User } from "../../lib/types.ts";

export interface RecordedCall {
  url: string;
  method: string;
  headers: Headers;
  body: RequestInit["body"];
  credentials: RequestInit["credentials"];
}

export type Handler = (call: RecordedCall) => Response | Promise<Response>;

export function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

export function noContent(): Response {
  return new Response(null, { status: 204 });
}

export function errorBody(status: number, code: string, message: string, details: unknown = null): Response {
  return json(status, { error: { code, message, details } });
}

export const USER: User = {
  id: "8d6f0c7e-0000-4000-8000-000000000001",
  email: "ada@example.com",
  full_name: "Ada Lovelace",
  email_verified: true,
  date_joined: "2026-01-01T00:00:00Z",
};

/** A fetch that routes by "METHOD path" (path without base or query) and records every call. */
export function mockFetch(routes: Record<string, Handler | Handler[]>): {
  fetch: FetchLike;
  calls: RecordedCall[];
} {
  const calls: RecordedCall[] = [];
  const counters = new Map<string, number>();
  const fetch: FetchLike = async (input, init) => {
    const call: RecordedCall = {
      url: input,
      method: init.method ?? "GET",
      headers: new Headers(init.headers),
      body: init.body,
      credentials: init.credentials,
    };
    calls.push(call);
    const path = input.replace(/^\/api\/v1/, "").split("?")[0];
    const key = `${call.method} ${path}`;
    const route = routes[key];
    if (!route) throw new Error(`Unexpected request: ${key}`);
    if (Array.isArray(route)) {
      const n = counters.get(key) ?? 0;
      counters.set(key, n + 1);
      const handler = route[Math.min(n, route.length - 1)];
      if (!handler) throw new Error(`No handler for ${key}`);
      return handler(call);
    }
    return route(call);
  };
  return { fetch, calls };
}

export function makeClient(
  fetch: FetchLike,
  overrides: Partial<ApiClientOptions> = {},
): { client: ApiClient; store: TokenStore } {
  const store = overrides.tokenStore ?? createTokenStore();
  const client = createApiClient({ fetch, ...overrides, tokenStore: store });
  return { client, store };
}

export function deferred<T>(): { promise: Promise<T>; resolve: (value: T) => void } {
  let resolve: (value: T) => void = () => {};
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}
