"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { useConversation, useSendChat } from "@/hooks/agent";
import { useSearchProfiles } from "@/hooks/preferences";
import { isApiError } from "@/lib/api/errors";
import { currentWorkflowId } from "@/lib/assistant";
import { cn } from "@/lib/cn";

import { MutationError, ErrorState } from "../common/query-state";
import { useAuth } from "../providers/auth-provider";
import { Alert } from "../ui/alert";
import { Button, buttonClasses } from "../ui/button";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { SkeletonList } from "../ui/skeleton";
import { ChatThread } from "./chat-thread";
import { Composer } from "./composer";
import { ContextPane } from "./context-pane";
import { ConversationList } from "./conversation-list";

type Panel = "conversations" | "context" | null;

function SendError({ error }: { error: unknown }) {
  if (!error) return null;
  if (isApiError(error) && error.code === "email_not_verified") {
    return (
      <Alert
        tone="warning"
        title="Verify your email to start a workflow"
        live="assertive"
        action={
          <Link href="/settings/account" className={buttonClasses("outline", "sm")}>
            Account settings
          </Link>
        }
      >
        {error.message}
      </Alert>
    );
  }
  return <MutationError error={error} title="The message was not sent" />;
}

/**
 * AI Job Assistant: conversations on the left, the thread and composer in the middle, and the
 * preference context plus live agent activity on the right. The open conversation is `?c=<id>`
 * in the URL so it survives a reload and can be linked from a workflow.
 */
export function AssistantView() {
  const params = useSearchParams();
  const router = useRouter();
  const { user } = useAuth();
  const conversationId = params.get("c") || null;
  const conversation = useConversation(conversationId);
  const send = useSendChat();
  const profiles = useSearchProfiles();
  const [profileId, setProfileId] = useState("");
  const [panel, setPanel] = useState<Panel>(null);

  const messages = conversation.data?.messages ?? [];
  const workflowId = currentWorkflowId(messages);
  const pending = send.isPending ? (send.variables?.message ?? null) : null;

  async function onSend(message: string): Promise<boolean> {
    try {
      const response = await send.mutateAsync({
        message,
        conversation_id: conversationId ?? undefined,
        search_profile_id: profileId || undefined,
      });
      if (response.conversation_id !== conversationId) {
        router.replace(`/assistant?c=${encodeURIComponent(response.conversation_id)}`, { scroll: false });
      }
      return true;
    } catch {
      // Shown by <SendError> from the mutation state.
      return false;
    }
  }

  function startNew() {
    send.reset();
    setPanel(null);
    router.push("/assistant");
  }

  const toggle = (name: Exclude<Panel, null>) => setPanel((current) => (current === name ? null : name));

  return (
    <div className="mx-auto max-w-[96rem]">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
        <div className="grid gap-0.5">
          <h1 className="text-2xl font-semibold tracking-tight">AI Job Assistant</h1>
          <p className="text-sm text-muted-foreground">
            Describe the jobs you want. The assistant plans the search, runs the agents, and reports back.
          </p>
        </div>
        <div className="flex gap-2 lg:hidden">
          <Button
            size="sm"
            variant="outline"
            aria-expanded={panel === "conversations"}
            aria-controls="assistant-conversations"
            onClick={() => toggle("conversations")}
          >
            <Icon name="menu" /> Conversations
          </Button>
          <Button
            size="sm"
            variant="outline"
            aria-expanded={panel === "context"}
            aria-controls="assistant-context"
            onClick={() => toggle("context")}
          >
            <Icon name="agents" /> Context and activity
          </Button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)] xl:grid-cols-[15rem_minmax(0,1fr)_19rem]">
        <aside
          id="assistant-conversations"
          className={cn("lg:block", panel === "conversations" ? "block" : "hidden")}
        >
          <ConversationList activeId={conversationId} onNew={startNew} />
        </aside>

        <section
          aria-label="Chat"
          className="flex min-h-[32rem] flex-col overflow-hidden rounded-xl border border-border bg-card lg:h-[calc(100dvh-12rem)]"
        >
          <div className="flex-1 overflow-y-auto p-4 sm:p-5">
            {conversationId && conversation.isPending ? (
              <SkeletonList rows={3} label="Loading conversation" />
            ) : conversationId && conversation.isError ? (
              isApiError(conversation.error) && conversation.error.status === 404 ? (
                <EmptyState
                  title="Conversation not found"
                  description="It may have been deleted."
                  action={<Button onClick={startNew}>Start a new conversation</Button>}
                />
              ) : (
                <ErrorState
                  error={conversation.error}
                  title="Could not load this conversation"
                  onRetry={() => conversation.refetch()}
                />
              )
            ) : messages.length === 0 && !pending ? (
              <EmptyState
                icon={<Icon name="assistant" />}
                title="What are you looking for?"
                description="Ask for roles, locations, work modes, experience level, and how recent the postings should be. Pick an example below to start."
              />
            ) : (
              <ChatThread messages={messages} pendingMessage={pending} />
            )}
          </div>
          <div className="grid gap-2 px-3 pt-2 empty:hidden sm:px-4">
            {user && !user.email_verified ? (
              <Alert tone="warning">
                Verify your email address before the assistant can run workflows for you.
              </Alert>
            ) : null}
            <SendError error={send.error} />
          </div>
          <Composer
            onSend={onSend}
            sending={send.isPending}
            profiles={profiles.data?.results ?? []}
            profileId={profileId}
            onProfileChange={setProfileId}
            showExamples={messages.length === 0}
          />
        </section>

        <aside
          id="assistant-context"
          aria-label="Context and agent activity"
          className={cn(
            "lg:col-span-2 xl:col-span-1 xl:block xl:overflow-y-auto",
            panel === "context" ? "block" : "hidden lg:block",
          )}
        >
          <ContextPane workflowId={workflowId} />
        </aside>
      </div>
    </div>
  );
}
