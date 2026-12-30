"use client";

import { useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { characterCount, checkMessage, EXAMPLE_PROMPTS, shouldSubmitOnKey } from "@/lib/assistant";
import { cn } from "@/lib/cn";
import type { SearchProfile } from "@/lib/types";

import { Button } from "../ui/button";
import { Icon } from "../ui/icons";
import { Select } from "../ui/select";
import { Textarea } from "../ui/textarea";

/**
 * Message box. Enter sends, Shift+Enter adds a line, the counter tracks the 4000-character
 * limit, and everything is disabled while a message is being sent. The text is cleared only
 * after the server accepted the message, so nothing is lost on an error.
 */
export function Composer({
  onSend,
  sending,
  profiles,
  profileId,
  onProfileChange,
  showExamples,
}: {
  onSend: (message: string) => Promise<boolean>;
  sending: boolean;
  profiles: readonly SearchProfile[];
  profileId: string;
  onProfileChange: (id: string) => void;
  showExamples: boolean;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const count = characterCount(text);

  async function submit() {
    if (sending) return;
    const checked = checkMessage(text);
    if (checked.error) {
      setError(checked.error);
      return;
    }
    setError(null);
    if (await onSend(checked.message)) setText("");
    textarea.current?.focus();
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submit();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      shouldSubmitOnKey({
        key: event.key,
        shiftKey: event.shiftKey,
        isComposing: event.nativeEvent.isComposing,
      })
    ) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <form onSubmit={onSubmit} noValidate className="grid gap-2 border-t border-border bg-card p-3 sm:p-4">
      {showExamples ? (
        <div className="grid gap-1.5">
          <p className="text-xs font-medium text-muted-foreground">Try an example</p>
          <ul className="flex flex-wrap gap-2">
            {EXAMPLE_PROMPTS.map((example) => (
              <li key={example.label}>
                <button
                  type="button"
                  disabled={sending}
                  onClick={() => {
                    setText(example.text);
                    setError(null);
                    textarea.current?.focus();
                  }}
                  title={example.text}
                  className="rounded-full border border-border bg-background px-3 py-1 text-left text-xs hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50"
                >
                  {example.label}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <label htmlFor={`${id}-message`} className="sr-only">
        Message the assistant
      </label>
      <Textarea
        ref={textarea}
        id={`${id}-message`}
        rows={3}
        value={text}
        disabled={sending}
        placeholder="Describe the jobs you want: roles, places, work mode, how recent…"
        aria-invalid={error || count.over ? true : undefined}
        aria-describedby={`${id}-help ${id}-count${error ? ` ${id}-error` : ""}`}
        onChange={(e) => {
          setText(e.target.value);
          if (error) setError(null);
        }}
        onKeyDown={onKeyDown}
        className="resize-y"
      />
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-xs font-medium text-danger">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <label htmlFor={`${id}-profile`} className="text-xs text-muted-foreground">
            Search profile
          </label>
          <Select
            id={`${id}-profile`}
            className="h-8 w-auto max-w-[14rem] text-xs"
            value={profileId}
            disabled={sending}
            onChange={(e) => onProfileChange(e.target.value)}
          >
            <option value="">None (use my message)</option>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
                {p.is_default ? " (default)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <p id={`${id}-help`} className="hidden text-xs text-muted-foreground md:block">
          Enter to send · Shift+Enter for a new line
        </p>
        <p
          id={`${id}-count`}
          className={cn(
            "ml-auto text-xs tabular-nums",
            count.over ? "font-medium text-danger" : "text-muted-foreground",
          )}
          aria-live={count.remaining < 200 ? "polite" : "off"}
        >
          {count.label}
        </p>
        <Button type="submit" size="sm" loading={sending} disabled={count.over}>
          <Icon name="send" /> Send
        </Button>
      </div>
    </form>
  );
}
