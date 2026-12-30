// Framework-free API client: bearer token from memory, one shared refresh on 401, typed errors.
import type { TokenResponse } from "../types.ts";
import { ApiError, apiErrorFromBody, networkError } from "./errors.ts";
import type { TokenStore } from "./token-store.ts";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
export type QueryValue = string | number | boolean | null | undefined | ReadonlyArray<string>;
export type QueryParams = Record<string, QueryValue>;

export interface RequestOptions {
  method?: HttpMethod;
  query?: QueryParams;
  /** JSON body. Sets Content-Type: application/json. */
  json?: unknown;
  /** Multipart body. Content-Type is left to the browser so it can add the boundary. */
  formData?: FormData;
  /** Attach the access token and retry once after a refresh on 401. Default true. */
  auth?: boolean;
  /** Send X-CSRF-Protection: 1 (required by the cookie-based refresh and logout endpoints). */
  csrf?: boolean;
  /** Accept header. Default application/json. */
  accept?: string;
  /** Extra request headers (for example Last-Event-ID on an event stream). */
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export interface DownloadResult {
  blob: Blob;
  filename: string | null;
}

export type FetchLike = (input: string, init: RequestInit) => Promise<Response>;

export interface ApiClientOptions {
  tokenStore: TokenStore;
  fetch?: FetchLike;
  /** Path prefix for every endpoint. Same-origin through the Next.js rewrite by default. */
  baseUrl?: string;
  /** Called once when a refresh attempt proves the session is gone. */
  onSessionExpired?: () => void;
  /** Optional cross-tab mutex around refresh (e.g. Web Locks) so two tabs never rotate the same cookie. */
  refreshLock?: <T>(task: () => Promise<T>) => Promise<T>;
  /** Request-ID generator for log correlation. */
  requestId?: () => string;
}

export interface ApiClient {
  request<T>(path: string, options?: RequestOptions): Promise<T>;
  download(path: string, options?: RequestOptions): Promise<DownloadResult>;
  /**
   * The raw response with an unread body (for streaming). Same auth as request(): bearer token,
   * one shared refresh on 401, then one retry. Non-2xx answers still throw ApiError.
   */
  stream(path: string, options?: RequestOptions): Promise<Response>;
  /** Resolves with the new session, or null when the refresh cookie is missing, expired, or revoked. */
  refresh(): Promise<TokenResponse | null>;
  readonly tokenStore: TokenStore;
}

export const CSRF_HEADER = "X-CSRF-Protection";
export const REFRESH_PATH = "/auth/refresh/";

/** Django routes end with "/"; normalize so the client never depends on a redirect. */
export function normalizePath(path: string): string {
  const withLeading = path.startsWith("/") ? path : `/${path}`;
  return withLeading.endsWith("/") ? withLeading : `${withLeading}/`;
}

export function buildQueryString(query: QueryParams | undefined): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [key, raw] of Object.entries(query)) {
    if (raw === undefined || raw === null || raw === "") continue;
    if (Array.isArray(raw)) {
      if (raw.length) params.set(key, raw.join(","));
      continue;
    }
    params.set(key, String(raw));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export function buildUrl(baseUrl: string, path: string, query?: QueryParams): string {
  return `${baseUrl.replace(/\/+$/, "")}${normalizePath(path)}${buildQueryString(query)}`;
}

/** Filename from a Content-Disposition header (RFC 6266 filename* preferred). */
export function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const star = /filename\*\s*=\s*([^']*)''([^;]+)/i.exec(header);
  if (star?.[2]) {
    try {
      return decodeURIComponent(star[2].trim().replace(/^"|"$/g, ""));
    } catch {
      // fall through to the plain filename parameter
    }
  }
  const plain = /filename\s*=\s*("([^"]*)"|[^;]+)/i.exec(header);
  const value = plain?.[2] ?? plain?.[1];
  return value ? value.trim() : null;
}

async function readJson(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined;
  const type = response.headers.get("content-type") ?? "";
  if (!type.includes("json")) return undefined;
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

function isTokenResponse(value: unknown): value is TokenResponse {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return typeof record.access === "string" && typeof record.user === "object" && record.user !== null;
}

export function createApiClient(options: ApiClientOptions): ApiClient {
  const store = options.tokenStore;
  const fetchImpl: FetchLike = options.fetch ?? ((input, init) => globalThis.fetch(input, init));
  const baseUrl = options.baseUrl ?? "/api/v1";
  const lock = options.refreshLock ?? (<T>(task: () => Promise<T>) => task());
  let refreshInFlight: Promise<TokenResponse | null> | null = null;

  function headersFor(opts: RequestOptions, withToken: boolean): Headers {
    const headers = new Headers({ Accept: opts.accept ?? "application/json" });
    for (const [name, value] of Object.entries(opts.headers ?? {})) headers.set(name, value);
    if (opts.json !== undefined) headers.set("Content-Type", "application/json");
    if (opts.csrf) headers.set(CSRF_HEADER, "1");
    const requestId = options.requestId?.();
    if (requestId) headers.set("X-Request-ID", requestId);
    const token = withToken ? store.getAccessToken() : null;
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return headers;
  }

  async function send(path: string, opts: RequestOptions, withToken: boolean): Promise<Response> {
    const init: RequestInit = {
      method: opts.method ?? "GET",
      headers: headersFor(opts, withToken),
      credentials: "include",
      signal: opts.signal,
    };
    if (opts.formData) init.body = opts.formData;
    else if (opts.json !== undefined) init.body = JSON.stringify(opts.json);
    try {
      return await fetchImpl(buildUrl(baseUrl, path, opts.query), init);
    } catch (cause) {
      throw networkError(cause);
    }
  }

  function expire(): void {
    const wasAuthenticated = store.getSnapshot().status !== "signed_out";
    store.clear();
    if (wasAuthenticated) options.onSessionExpired?.();
  }

  async function doRefresh(): Promise<TokenResponse | null> {
    const response = await send(REFRESH_PATH, { method: "POST", csrf: true }, false);
    const body = await readJson(response);
    if (response.ok && isTokenResponse(body)) {
      store.setSession(body.access, body.user);
      return body;
    }
    if (response.status === 401) {
      expire();
      return null;
    }
    throw apiErrorFromBody(response.status, body);
  }

  function refresh(): Promise<TokenResponse | null> {
    if (!refreshInFlight) {
      refreshInFlight = lock(doRefresh).finally(() => {
        refreshInFlight = null;
      });
    }
    return refreshInFlight;
  }

  async function execute(path: string, opts: RequestOptions): Promise<Response> {
    const auth = opts.auth ?? true;
    const tokenUsed = auth ? store.getAccessToken() : null;
    let response = await send(path, opts, auth);
    if (response.status === 401 && auth) {
      // Another request may already have refreshed while this one was in flight.
      const current = store.getAccessToken();
      const renewed = current && current !== tokenUsed ? true : (await refresh()) !== null;
      if (!renewed) {
        throw new ApiError(401, "session_expired", "Your session ended. Sign in again.", null);
      }
      response = await send(path, opts, true);
      if (response.status === 401) {
        const body = await readJson(response);
        expire();
        throw apiErrorFromBody(401, body);
      }
    }
    if (!response.ok) {
      throw apiErrorFromBody(response.status, await readJson(response));
    }
    return response;
  }

  return {
    tokenStore: store,
    refresh,
    async request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
      const response = await execute(path, opts);
      return (await readJson(response)) as T;
    },
    async download(path: string, opts: RequestOptions = {}): Promise<DownloadResult> {
      const response = await execute(path, opts);
      return {
        blob: await response.blob(),
        filename: filenameFromDisposition(response.headers.get("content-disposition")),
      };
    },
    stream(path: string, opts: RequestOptions = {}): Promise<Response> {
      return execute(path, opts);
    },
  };
}
