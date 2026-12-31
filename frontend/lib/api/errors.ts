// Typed errors for every failed API call. The backend always answers errors with
// {"error": {"code", "message", "details"}} (backend/apps/core/exceptions.py).

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  /** Field name -> messages, when the server returned a validation map. */
  get fieldErrors(): Record<string, string[]> {
    return fieldErrorsFromDetails(this.details);
  }
}

/** Status 0 marks a request that never got an HTTP response (offline, DNS, CORS, aborted). */
export const NETWORK_ERROR_CODE = "network_error";

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const STATUS_FALLBACK: Record<number, string> = {
  400: "The request was not valid.",
  401: "Sign in again.",
  403: "You do not have permission to do that.",
  404: "Not found.",
  409: "That conflicts with existing data.",
  413: "The file is larger than the upload limit.",
  422: "The request could not be processed.",
  429: "Too many requests. Wait a moment and try again.",
  500: "The server hit an error. Check backend/var/server.log for details.",
  504: "The server took too long to answer. Try again.",
  502: "An upstream service is unavailable. Try again later.",
  503: "The service is temporarily unavailable. Try again.",
};

/** Build an ApiError from a parsed (or unparseable) error body. Never throws. */
export function apiErrorFromBody(status: number, body: unknown): ApiError {
  if (isRecord(body) && isRecord(body.error)) {
    const { code, message, details } = body.error;
    return new ApiError(
      status,
      typeof code === "string" && code ? code : `http_${status}`,
      typeof message === "string" && message ? message : (STATUS_FALLBACK[status] ?? "Request failed."),
      details ?? null,
    );
  }
  return new ApiError(status, `http_${status}`, STATUS_FALLBACK[status] ?? "Request failed.", null);
}

export function networkError(cause: unknown): ApiError {
  const aborted = cause instanceof Error && cause.name === "AbortError";
  return new ApiError(
    0,
    aborted ? "aborted" : NETWORK_ERROR_CODE,
    aborted
      ? "The request was cancelled."
      : "Could not reach CareerPilot. Check your connection and try again.",
    null,
  );
}

function messagesOf(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(messagesOf);
  if (isRecord(value)) return Object.values(value).flatMap(messagesOf);
  return [];
}

/**
 * DRF validation details are `{field: [messages]}`; nested serializers nest the same way.
 * Nested keys are joined with "." (e.g. `payload.title`). Top-level lists map to "_form".
 */
export function fieldErrorsFromDetails(details: unknown, prefix = ""): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  if (Array.isArray(details) || typeof details === "string") {
    const messages = messagesOf(details);
    if (messages.length) out[prefix || "_form"] = messages;
    return out;
  }
  if (!isRecord(details)) return out;
  for (const [key, value] of Object.entries(details)) {
    const name =
      key === "non_field_errors" || key === "detail" ? prefix || "_form" : prefix ? `${prefix}.${key}` : key;
    if (isRecord(value)) {
      Object.assign(out, fieldErrorsFromDetails(value, name));
    } else {
      const messages = messagesOf(value);
      if (messages.length) out[name] = [...(out[name] ?? []), ...messages];
    }
  }
  return out;
}

/** Every message in a details value, flattened, for compact display. */
export function flattenMessages(details: unknown): string[] {
  return messagesOf(details);
}

/** A human-readable message for any thrown value. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong.";
}
