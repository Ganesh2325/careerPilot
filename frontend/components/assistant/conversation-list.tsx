"use client";

import Link from "next/link";
import { useState } from "react";

import { useConversations } from "@/hooks/agent";
import { cn } from "@/lib/cn";
import { formatDateTime, relativeTime } from "@/lib/format";

import { ErrorState } from "../common/query-state";
import { Button } from "../ui/button";
import { Icon } from "../ui/icons";
import { SkeletonList } from "../ui/skeleton";

export function ConversationList({ activeId, onNew }: { activeId: string | null; onNew: () => void }) {
  const [page, setPage] = useState(1);
  const conversations = useConversations(page);
  return (
    <nav aria-label="Conversations" className="grid content-start gap-3">
      <Button onClick={onNew} variant="outline" className="w-full">
        <Icon name="plus" /> New conversation
      </Button>
      {conversations.isPending ? (
        <SkeletonList rows={4} label="Loading conversations" />
      ) : conversations.isError ? (
        <ErrorState
          error={conversations.error}
          title="Could not load conversations"
          onRetry={() => conversations.refetch()}
        />
      ) : conversations.data.results.length === 0 ? (
        <p className="px-1 text-sm text-muted-foreground">No conversations yet.</p>
      ) : (
        <>
          <ul className="grid gap-1">
            {conversations.data.results.map((c) => {
              const active = c.id === activeId;
              const when = c.last_message_at ?? c.created_at;
              return (
                <li key={c.id}>
                  <Link
                    href={`/assistant?c=${encodeURIComponent(c.id)}`}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "grid gap-0.5 rounded-lg px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-ring",
                      active ? "bg-accent text-accent-foreground" : "hover:bg-muted",
                    )}
                  >
                    <span className="truncate font-medium">{c.title || "Untitled conversation"}</span>
                    <time
                      dateTime={when}
                      title={formatDateTime(when)}
                      className="text-xs text-muted-foreground"
                    >
                      {relativeTime(when) ?? formatDateTime(when)}
                    </time>
                  </Link>
                </li>
              );
            })}
          </ul>
          {conversations.data.previous || conversations.data.next ? (
            <div className="flex justify-between gap-2">
              <Button
                size="sm"
                variant="ghost"
                disabled={!conversations.data.previous}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <Icon name="chevronLeft" /> Newer
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={!conversations.data.next}
                onClick={() => setPage((p) => p + 1)}
              >
                Older <Icon name="chevronRight" />
              </Button>
            </div>
          ) : null}
        </>
      )}
    </nav>
  );
}
