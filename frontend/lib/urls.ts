// External URLs come from job sources and users. Only http(s) URLs are ever rendered as links.

/** The URL as a string when it is an absolute http(s) URL, otherwise null. */
export function safeExternalUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value.trim());
    return url.protocol === "https:" || url.protocol === "http:" ? url.toString() : null;
  } catch {
    return null;
  }
}

/** Host name for display ("boards.greenhouse.io"), or null. */
export function displayHost(value: string | null | undefined): string | null {
  const safe = safeExternalUrl(value);
  return safe ? new URL(safe).host : null;
}
