// AI Job Assistant composer rules and conversation helpers.
import type { ChatMessage, SearchProfile } from "./types.ts";

/** The chat endpoint accepts 1-4000 characters. */
export const MAX_MESSAGE_LENGTH = 4000;

/** The two example requests from the product spec, offered as starting points. */
export const EXAMPLE_PROMPTS: ReadonlyArray<{ label: string; text: string }> = [
  {
    label: "Full Stack and Backend roles in India",
    text: "Find 30 relevant Full Stack Developer and Backend Developer opportunities in India posted in the last 7 days that fit my verified profile. Skip jobs I have already applied to.",
  },
  {
    label: "AI Engineer roles in Bengaluru, Hyderabad, Pune, remote",
    text: "Search for AI Engineer positions in Bengaluru, Hyderabad, Pune, and remote India. Prefer roles that use Python and LLMs, and leave out roles that need more than 3 years of experience.",
  },
];

/** Trimmed message, or an error for an empty or too-long one. */
export function checkMessage(raw: string): { message: string; error: string | null } {
  const message = raw.trim();
  if (!message) return { message, error: "Type a message first." };
  if (message.length > MAX_MESSAGE_LENGTH)
    return { message, error: `Keep it under ${MAX_MESSAGE_LENGTH.toLocaleString("en-US")} characters.` };
  return { message, error: null };
}

/** "123 / 4,000"; `over` when the limit is exceeded. */
export function characterCount(raw: string): { label: string; over: boolean; remaining: number } {
  const length = raw.length;
  return {
    label: `${length.toLocaleString("en-US")} / ${MAX_MESSAGE_LENGTH.toLocaleString("en-US")}`,
    over: length > MAX_MESSAGE_LENGTH,
    remaining: MAX_MESSAGE_LENGTH - length,
  };
}

/** Enter sends; Shift+Enter adds a newline; never send while an IME is composing text. */
export function shouldSubmitOnKey(event: { key: string; shiftKey: boolean; isComposing?: boolean }): boolean {
  return event.key === "Enter" && !event.shiftKey && !event.isComposing;
}

/**
 * Message ids that should carry the inline workflow card: the first message per workflow, so a
 * later message about the same workflow does not repeat the card.
 */
export function workflowCardMessageIds(messages: readonly ChatMessage[]): Set<string> {
  const seen = new Set<string>();
  const ids = new Set<string>();
  for (const message of messages) {
    if (!message.workflow_id || seen.has(message.workflow_id)) continue;
    seen.add(message.workflow_id);
    ids.add(message.id);
  }
  return ids;
}

/** The workflow the conversation is currently about: the latest one referenced. */
export function currentWorkflowId(messages: readonly ChatMessage[]): string | null {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const id = messages[i]?.workflow_id;
    if (id) return id;
  }
  return null;
}

/** The profile used as context: the default one, else the first active one. */
export function contextProfile(profiles: readonly SearchProfile[]): SearchProfile | null {
  return profiles.find((p) => p.is_default) ?? profiles.find((p) => p.is_active) ?? null;
}
