// Resume upload pre-checks and messages for the backend's upload error codes.
// The server re-validates everything (content sniffing, macros, malware scan).

export const MAX_RESUME_BYTES = 5 * 1024 * 1024;
export const RESUME_EXTENSIONS = [".pdf", ".docx", ".txt"] as const;
export const RESUME_ACCEPT =
  ".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain";

export interface FileLike {
  name: string;
  size: number;
  type: string;
}

export function fileExtension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

/** Returns an error message, or null when the file may be sent. */
export function precheckResumeFile(file: FileLike, maxBytes = MAX_RESUME_BYTES): string | null {
  const ext = fileExtension(file.name);
  if (ext === ".doc") return "Legacy .doc files are not supported. Save as DOCX or PDF.";
  if (ext === ".docm") return "Macro-enabled Word files are not accepted.";
  if (!(RESUME_EXTENSIONS as readonly string[]).includes(ext)) return "Upload a PDF, DOCX, or TXT file.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > maxBytes) return `The file is larger than ${Math.floor(maxBytes / (1024 * 1024))} MB.`;
  return null;
}

const UPLOAD_ERROR_MESSAGES: Record<string, string> = {
  consent_required: "Allow resume processing in Privacy settings before uploading a resume.",
  file_too_large: "The file is larger than 5 MB.",
  empty_file: "The file is empty.",
  unsupported_type: "Upload a PDF, DOCX, or TXT file.",
  type_mismatch: "The file's content does not match its extension.",
  unrecognized_content: "The file is not a readable PDF, DOCX, or text file.",
  macro_enabled: "Macro-enabled Word files are not accepted.",
  malware_detected: "The file failed the malware scan and was not stored.",
  scan_unavailable: "Upload scanning is temporarily unavailable. Try again in a few minutes.",
  encrypted: "Password-protected documents are not supported.",
  corrupt_file: "The file is damaged. Export it again and retry.",
  archive_too_complex: "The DOCX file is too complex to process safely.",
  archive_too_large: "The DOCX file expands to an unsafe size.",
};

/** Prefer the server's message; fall back to a known message for the code. */
export function uploadErrorMessage(code: string, serverMessage?: string): string {
  if (serverMessage && serverMessage.trim()) return serverMessage;
  return UPLOAD_ERROR_MESSAGES[code] ?? "The upload failed. Try again.";
}

export function knownUploadError(code: string): boolean {
  return code in UPLOAD_ERROR_MESSAGES;
}
