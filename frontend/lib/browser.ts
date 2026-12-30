// Browser-only helpers (DOM APIs). Kept out of the pure modules that run under node:test.
import type { DownloadResult } from "./api/client.ts";

/** Save a fetched file. Downloads go through fetch because they need the in-memory bearer token. */
export function saveDownload(result: DownloadResult, fallbackName: string): void {
  const url = URL.createObjectURL(result.blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = result.filename ?? fallbackName;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
