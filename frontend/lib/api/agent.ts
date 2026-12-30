// /api/v1/agent/* (Phase 3 contract: chat, conversations, workflows, events, activity, settings, usage).
import type {
  AgentActivity,
  AgentDefinition,
  AgentSettings,
  AgentUsage,
  ChatInput,
  ChatResponse,
  ConversationDetail,
  ConversationSummary,
  Paginated,
  WorkflowDetail,
  WorkflowEventsPage,
  WorkflowListQuery,
  WorkflowSummary,
} from "../types.ts";
import { api } from "./instance.ts";

const enc = encodeURIComponent;
const workflow = (id: string, action = "") => `/agent/workflows/${enc(id)}/${action}`;

/** 202 with a workflow when one started; 200 with `workflow: null` when the assistant asks back. */
export function sendChat(body: ChatInput): Promise<ChatResponse> {
  const json: ChatInput = { message: body.message };
  if (body.conversation_id) json.conversation_id = body.conversation_id;
  if (body.search_profile_id) json.search_profile_id = body.search_profile_id;
  return api().request<ChatResponse>("/agent/chat/", { method: "POST", json });
}

export function listConversations(page = 1): Promise<Paginated<ConversationSummary>> {
  return api().request<Paginated<ConversationSummary>>("/agent/conversations/", { query: { page } });
}

export function getConversation(id: string): Promise<ConversationDetail> {
  return api().request<ConversationDetail>(`/agent/conversations/${enc(id)}/`);
}

export function listWorkflows(query: WorkflowListQuery = {}): Promise<Paginated<WorkflowSummary>> {
  return api().request<Paginated<WorkflowSummary>>("/agent/workflows/", {
    query: { page: query.page ?? 1, status: query.status },
  });
}

export function getWorkflow(id: string): Promise<WorkflowDetail> {
  return api().request<WorkflowDetail>(workflow(id));
}

export function cancelWorkflow(id: string): Promise<WorkflowDetail> {
  return api().request<WorkflowDetail>(workflow(id, "cancel/"), { method: "POST" });
}

/** 409 when the task is not in the failed state. */
export function retryTask(taskId: string): Promise<WorkflowDetail> {
  return api().request<WorkflowDetail>(`/agent/tasks/${enc(taskId)}/retry/`, { method: "POST" });
}

/** Events with sequence > `after` (the polling fallback). */
export function getWorkflowEvents(
  id: string,
  after: number,
  signal?: AbortSignal,
): Promise<WorkflowEventsPage> {
  return api().request<WorkflowEventsPage>(workflow(id, "events/"), { query: { after }, signal });
}

/**
 * Opens the text/event-stream. EventSource cannot send the Authorization header, so this goes
 * through the API client (bearer token, shared refresh on 401) and returns the unread response.
 */
export function openWorkflowStream(
  id: string,
  options: { lastEventId: string | null; signal?: AbortSignal },
): Promise<Response> {
  const headers: Record<string, string> = { "Cache-Control": "no-cache" };
  if (options.lastEventId) headers["Last-Event-ID"] = options.lastEventId;
  return api().stream(workflow(id, "stream/"), {
    accept: "text/event-stream",
    headers,
    query: options.lastEventId ? { after: options.lastEventId } : undefined,
    signal: options.signal,
  });
}

export function getActivity(): Promise<AgentActivity> {
  return api().request<AgentActivity>("/agent/activity/");
}

export function listAgents(): Promise<AgentDefinition[]> {
  return api().request<AgentDefinition[]>("/agent/agents/");
}

export function getAgentSettings(): Promise<AgentSettings> {
  return api().request<AgentSettings>("/agent/settings/");
}

export function updateAgentSettings(body: AgentSettings): Promise<AgentSettings> {
  return api().request<AgentSettings>("/agent/settings/", { method: "PUT", json: body });
}

export function getUsage(days = 7): Promise<AgentUsage> {
  return api().request<AgentUsage>("/agent/usage/", { query: { days } });
}
