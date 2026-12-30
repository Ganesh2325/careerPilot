"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import * as agent from "@/lib/api/agent";
import { activityPollInterval } from "@/lib/agent-format";
import { followWorkflowEvents, type LiveMode } from "@/lib/live-events";
import { queryKeys } from "@/lib/query-keys";
import type {
  AgentSettings,
  ChatInput,
  ConversationDetail,
  WorkflowDetail,
  WorkflowEvent,
  WorkflowListQuery,
} from "@/lib/types";
import { applyWorkflowEvents, eventEffects, isWorkflowTerminal } from "@/lib/workflow-state";

const workflowLists = [...queryKeys.workflows, "list"] as const;
const conversationLists = [...queryKeys.conversations, "list"] as const;

/** A workflow started, changed or finished: refresh everything that summarizes workflows. */
function invalidateWorkflowSummaries(qc: QueryClient): void {
  void qc.invalidateQueries({ queryKey: workflowLists });
  void qc.invalidateQueries({ queryKey: queryKeys.activity });
  void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
}

/** A workflow finished: new jobs, match scores, tailored resumes, usage and a closing message may exist now. */
function invalidateAfterWorkflow(qc: QueryClient): void {
  invalidateWorkflowSummaries(qc);
  void qc.invalidateQueries({ queryKey: queryKeys.jobs });
  void qc.invalidateQueries({ queryKey: queryKeys.generationLists });
  void qc.invalidateQueries({ queryKey: [...queryKeys.agent, "usage"] });
  void qc.invalidateQueries({ queryKey: queryKeys.conversations });
}

// ----------------------------------------------------------------------------- conversations

export function useConversations(page = 1) {
  return useQuery({
    queryKey: queryKeys.conversationList(page),
    queryFn: () => agent.listConversations(page),
    placeholderData: keepPreviousData,
  });
}

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: queryKeys.conversation(id ?? ""),
    queryFn: () => agent.getConversation(id ?? ""),
    enabled: Boolean(id),
  });
}

export function useSendChat() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: ChatInput) => agent.sendChat(input),
    onSuccess: (response) => {
      const key = queryKeys.conversation(response.conversation_id);
      qc.setQueryData<ConversationDetail>(key, (old) => {
        const ids = new Set([response.user_message.id, response.assistant_message.id]);
        const earlier = old ? old.messages.filter((m) => !ids.has(m.id)) : [];
        return {
          id: response.conversation_id,
          title: old?.title ?? "",
          created_at: old?.created_at ?? response.user_message.created_at,
          messages: [...earlier, response.user_message, response.assistant_message],
        };
      });
      // The server names new conversations; fetch the real title and order.
      void qc.invalidateQueries({ queryKey: key });
      void qc.invalidateQueries({ queryKey: conversationLists });
      if (response.workflow) invalidateWorkflowSummaries(qc);
    },
  });
}

// ----------------------------------------------------------------------------- workflows

export function useWorkflows(query: WorkflowListQuery = {}) {
  return useQuery({
    queryKey: queryKeys.workflowList(query),
    queryFn: () => agent.listWorkflows(query),
    placeholderData: keepPreviousData,
  });
}

export function useWorkflow(id: string | null) {
  return useQuery({
    queryKey: queryKeys.workflow(id ?? ""),
    queryFn: () => agent.getWorkflow(id ?? ""),
    enabled: Boolean(id),
  });
}

export type LiveState = LiveMode | "idle";

/**
 * Workflow detail kept current with live events. Fetches the detail, then follows the
 * fetch-based SSE stream (polling `events/?after=` as the fallback) while the workflow is not
 * terminal, applying each event to the cached detail with the idempotent reducer. A report or a
 * terminal status refetches the detail. The subscription stops on unmount or when `id` changes.
 */
export function useWorkflowLive(id: string | null) {
  const qc = useQueryClient();
  const query = useWorkflow(id);
  const [mode, setMode] = useState<LiveState>("idle");
  // Highest applied sequence, per workflow id, so a restarted effect resumes instead of replaying.
  const applied = useRef<{ id: string | null; sequence: number }>({ id: null, sequence: 0 });
  const status = query.data?.status;
  const live = Boolean(id) && status !== undefined && !isWorkflowTerminal(status);

  useEffect(() => {
    if (!id || !live) return;
    if (applied.current.id !== id) applied.current = { id, sequence: 0 };
    const controller = new AbortController();
    const key = queryKeys.workflow(id);

    function onEvents(events: WorkflowEvent[]) {
      if (controller.signal.aborted || !id) return;
      const current = qc.getQueryData<WorkflowDetail>(key);
      if (current) {
        const next = applyWorkflowEvents(
          { workflow: current, lastSequence: applied.current.sequence },
          events,
        );
        applied.current = { id, sequence: next.lastSequence };
        if (next.workflow !== current) qc.setQueryData(key, next.workflow);
      }
      const effects = eventEffects(events);
      if (effects.refetchDetail) void qc.invalidateQueries({ queryKey: key });
      if (effects.terminal) invalidateAfterWorkflow(qc);
      else if (effects.messages) void qc.invalidateQueries({ queryKey: queryKeys.conversations });
    }

    void followWorkflowEvents({
      openStream: (lastEventId, signal) => agent.openWorkflowStream(id, { lastEventId, signal }),
      fetchEvents: (after, signal) => agent.getWorkflowEvents(id, after, signal),
      onEvents,
      onMode: (next) => {
        if (!controller.signal.aborted) setMode(next);
      },
      after: applied.current.sequence,
      streamSupported: typeof ReadableStream !== "undefined" && typeof TextDecoder !== "undefined",
      signal: controller.signal,
    }).then((result) => {
      if (controller.signal.aborted) return;
      // The stream or the poll saw the end; make sure the final detail (with the report) is loaded.
      if (result.reason === "terminal") void qc.invalidateQueries({ queryKey: key });
    });
    return () => controller.abort();
  }, [id, live, qc]);

  const liveState: LiveState = live ? mode : status ? "ended" : "idle";
  return { ...query, liveState };
}

function onWorkflowChanged(qc: QueryClient, workflow: WorkflowDetail): void {
  qc.setQueryData(queryKeys.workflow(workflow.id), workflow);
  invalidateWorkflowSummaries(qc);
}

export function useCancelWorkflow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => agent.cancelWorkflow(id),
    onSuccess: (workflow) => onWorkflowChanged(qc, workflow),
  });
}

export function useRetryTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (taskId: string) => agent.retryTask(taskId),
    onSuccess: (workflow) => onWorkflowChanged(qc, workflow),
  });
}

// ----------------------------------------------------------------------------- activity, agents, settings

/** Polls every 3 s while a workflow runs and every 30 s otherwise; paused while the tab is hidden. */
export function useActivity(visible: boolean) {
  return useQuery({
    queryKey: queryKeys.activity,
    queryFn: agent.getActivity,
    staleTime: 2000,
    refetchInterval: (query) => activityPollInterval(query.state.data?.workflows_running ?? 0, visible),
    refetchIntervalInBackground: false,
    // TanStack Query's focus manager listens to visibilitychange: refresh when the tab returns.
    refetchOnWindowFocus: true,
  });
}

export function useAgentDefinitions() {
  return useQuery({ queryKey: queryKeys.agentDefinitions, queryFn: agent.listAgents, staleTime: 5 * 60_000 });
}

export function useAgentSettings() {
  return useQuery({ queryKey: queryKeys.agentSettings, queryFn: agent.getAgentSettings });
}

export function useUpdateAgentSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (settings: AgentSettings) => agent.updateAgentSettings(settings),
    onSuccess: (settings) => {
      qc.setQueryData(queryKeys.agentSettings, settings);
      void qc.invalidateQueries({ queryKey: queryKeys.activity });
    },
  });
}

export function useUsage(days = 7) {
  return useQuery({
    queryKey: queryKeys.usage(days),
    queryFn: () => agent.getUsage(days),
    staleTime: 60_000,
  });
}
