"use client";

import { useEffect, useMemo, useRef, type ReactNode } from "react";

import { workflowCardMessageIds } from "@/lib/assistant";
import { cn } from "@/lib/cn";
import { formatDateTime, relativeTime } from "@/lib/format";
import type { ChatMessage } from "@/lib/types";

import { LiveWorkflowCard } from "../agents/live-workflow-card";
import { Icon } from "../ui/icons";
import { Spinner } from "../ui/spinner";

function Bubble({
  message,
  children,
}: {
  message: Pick<ChatMessage, "role" | "content" | "created_at">;
  children?: ReactNode;
}) {
  if (message.role === "system") {
    return (
      <div className="mx-auto max-w-lg rounded-lg bg-muted px-3 py-2 text-center text-xs text-muted-foreground whitespace-pre-wrap">
        {message.content}
      </div>
    );
  }
  const mine = message.role === "user";
  return (
    <div className={cn("flex gap-3", mine ? "justify-end" : "justify-start")}>
      {!mine ? (
        <span
          aria-hidden="true"
          className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground"
        >
          <Icon name="assistant" className="h-4 w-4" />
        </span>
      ) : null}
      <div className={cn("grid min-w-0 gap-2", mine ? "max-w-[85%] justify-items-end" : "w-full max-w-3xl")}>
        <div
          className={cn(
            "rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap break-words",
            mine
              ? "rounded-br-sm bg-primary text-primary-foreground"
              : "rounded-bl-sm bg-muted text-foreground",
          )}
        >
          <span className="sr-only">{mine ? "You: " : "Assistant: "}</span>
          {message.content}
        </div>
        {message.created_at ? (
          <time
            dateTime={message.created_at}
            title={formatDateTime(message.created_at)}
            className="px-1 text-[11px] text-muted-foreground"
          >
            {relativeTime(message.created_at) ?? formatDateTime(message.created_at)}
          </time>
        ) : null}
        {children}
      </div>
    </div>
  );
}

/**
 * The conversation. Assistant messages that started a workflow carry its live card. Message
 * content is plain text (never HTML). Only additions are announced to screen readers, so live
 * card updates do not flood the log.
 */
export function ChatThread({
  messages,
  pendingMessage,
}: {
  messages: readonly ChatMessage[];
  /** The message being sent, shown until the server confirms it. */
  pendingMessage: string | null;
}) {
  const cardIds = useMemo(() => workflowCardMessageIds(messages), [messages]);
  const end = useRef<HTMLDivElement>(null);
  const count = messages.length + (pendingMessage ? 1 : 0);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [count]);

  return (
    <div className="grid gap-5">
      <ol
        role="log"
        aria-label="Conversation"
        aria-live="polite"
        aria-relevant="additions"
        className="grid gap-5"
      >
        {messages.map((message) => (
          <li key={message.id}>
            <Bubble message={message}>
              {message.workflow_id && cardIds.has(message.id) ? (
                <LiveWorkflowCard workflowId={message.workflow_id} />
              ) : null}
            </Bubble>
          </li>
        ))}
        {pendingMessage ? (
          <li>
            <Bubble message={{ role: "user", content: pendingMessage, created_at: "" }} />
            <p className="mt-3 flex items-center gap-2 pl-10 text-sm text-muted-foreground">
              <Spinner size="sm" label="" /> The assistant is reading your request…
            </p>
          </li>
        ) : null}
      </ol>
      <div ref={end} />
    </div>
  );
}
