// Client-side checks that mirror backend rules. The server stays the source of truth;
// these only give earlier feedback.

export type FieldErrors = Record<string, string | undefined>;

export function hasErrors(errors: FieldErrors): boolean {
  return Object.values(errors).some(Boolean);
}

// A small sample of the most common passwords. Django's CommonPasswordValidator checks
// about 20,000; this list only catches the obvious ones before the request is sent.
const COMMON_PASSWORDS = new Set([
  "password",
  "password1",
  "password12",
  "password123",
  "password1234",
  "passw0rd",
  "1234567890",
  "12345678910",
  "0123456789",
  "qwertyuiop",
  "qwerty1234",
  "qwerty12345",
  "1q2w3e4r5t",
  "iloveyou12",
  "letmein123",
  "welcome123",
  "admin12345",
  "abc1234567",
  "football123",
  "baseball123",
  "sunshine12",
  "princess12",
  "monkey1234",
  "dragon1234",
  "trustno1234",
  "superman123",
  "michael123",
  "changeme123",
  "aaaaaaaaaa",
]);

export interface PasswordRule {
  id: "length" | "not_numeric" | "not_common";
  label: string;
  met: boolean;
}

export const PASSWORD_MIN_LENGTH = 10;

export function passwordRules(password: string): PasswordRule[] {
  return [
    {
      id: "length",
      label: `At least ${PASSWORD_MIN_LENGTH} characters`,
      met: password.length >= PASSWORD_MIN_LENGTH,
    },
    { id: "not_numeric", label: "Not only numbers", met: password.length > 0 && !/^\d+$/.test(password) },
    {
      id: "not_common",
      label: "Not a common password",
      met: password.length > 0 && !COMMON_PASSWORDS.has(password.toLowerCase()),
    },
  ];
}

export function passwordError(password: string): string | undefined {
  if (!password) return "Enter a password.";
  const failed = passwordRules(password).find((rule) => !rule.met);
  return failed ? `Password must meet every rule: ${failed.label.toLowerCase()}.` : undefined;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function emailError(email: string): string | undefined {
  const value = email.trim();
  if (!value) return "Enter your email address.";
  if (value.length > 254 || !EMAIL_PATTERN.test(value)) return "Enter a valid email address.";
  return undefined;
}

export function requiredError(value: string, label: string): string | undefined {
  return value.trim() ? undefined : `${label} is required.`;
}

export function maxLengthError(value: string, max: number, label: string): string | undefined {
  return value.length > max ? `${label} must be at most ${max} characters.` : undefined;
}

/** Matches backend PARTIAL_DATE: YYYY or YYYY-MM. */
export const PARTIAL_DATE_PATTERN = /^\d{4}(-(0[1-9]|1[0-2]))?$/;

export function partialDateError(value: string): string | undefined {
  if (!value) return undefined;
  return PARTIAL_DATE_PATTERN.test(value) ? undefined : "Use YYYY or YYYY-MM.";
}

/** True when end is before start, comparing at the precision of the end date (as the backend does). */
export function endBeforeStart(start: string, end: string): boolean {
  if (!start || !end) return false;
  return end < start.slice(0, end.length);
}

export function httpUrlError(value: string, { required = false } = {}): string | undefined {
  const trimmed = value.trim();
  if (!trimmed) return required ? "Enter a URL." : undefined;
  try {
    const url = new URL(trimmed);
    if (url.protocol !== "http:" && url.protocol !== "https:") return "Use an http or https URL.";
    return undefined;
  } catch {
    return "Enter a full URL, including https://.";
  }
}

export function currencyError(value: string): string | undefined {
  if (!value) return undefined;
  return /^[A-Z]{3}$/.test(value) ? undefined : "Use a three-letter currency code, like USD or INR.";
}

/** Parse an optional whole number in [min, max]. Empty input is null. */
export function parseOptionalInt(
  raw: string,
  { min, max, label }: { min: number; max: number; label: string },
): { value: number | null; error?: string } {
  const trimmed = raw.trim();
  if (!trimmed) return { value: null };
  if (!/^\d+$/.test(trimmed)) return { value: null, error: `${label} must be a whole number.` };
  const value = Number(trimmed);
  if (value < min || value > max)
    return { value: null, error: `${label} must be between ${min} and ${max}.` };
  return { value };
}

/** Split a comma- or newline-separated string into trimmed, de-duplicated items. */
export function splitList(raw: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of raw.split(/[\n,]/)) {
    const item = part.trim();
    const key = item.toLowerCase();
    if (item && !seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

/** Matches the backend's board_token rule: ^[A-Za-z0-9_.-]{1,100}$. */
export function boardTokenError(value: string): string | undefined {
  const trimmed = value.trim();
  if (!trimmed) return "Enter the board name.";
  if (trimmed.length > 100) return "Board names are at most 100 characters.";
  return /^[A-Za-z0-9_.-]+$/.test(trimmed)
    ? undefined
    : "Use only letters, numbers, dots, dashes, and underscores.";
}

/**
 * A date input value ("YYYY-MM-DD") as an ISO datetime for posted_at. Noon UTC keeps the
 * calendar day stable across time zones; if that is still in the future, use now (the
 * backend rejects future posting dates).
 */
export function dateInputToIso(value: string, now: Date = new Date()): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const noon = new Date(`${value}T12:00:00Z`);
  if (Number.isNaN(noon.getTime())) return null;
  return noon.getTime() > now.getTime() ? now.toISOString() : noon.toISOString();
}

/** Today's date in the user's time zone as "YYYY-MM-DD" (for <input type="date" max>). */
export function todayInputValue(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
