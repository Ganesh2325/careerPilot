from django.urls import path

from . import api

urlpatterns = [
    path("chat/", api.ChatView.as_view(), name="agent-chat"),
    path("conversations/", api.ConversationListView.as_view(), name="agent-conversations"),
    path("conversations/<uuid:conversation_id>/", api.ConversationDetailView.as_view(), name="agent-conversation"),
    path("workflows/", api.WorkflowListView.as_view(), name="agent-workflows"),
    path("workflows/<uuid:workflow_id>/", api.WorkflowDetailView.as_view(), name="agent-workflow"),
    path("workflows/<uuid:workflow_id>/cancel/", api.WorkflowCancelView.as_view(), name="agent-workflow-cancel"),
    path("workflows/<uuid:workflow_id>/events/", api.WorkflowEventsView.as_view(), name="agent-workflow-events"),
    path("workflows/<uuid:workflow_id>/stream/", api.WorkflowStreamView.as_view(), name="agent-workflow-stream"),
    path("tasks/<uuid:task_id>/retry/", api.TaskRetryView.as_view(), name="agent-task-retry"),
    path("activity/", api.ActivityView.as_view(), name="agent-activity"),
    path("agents/", api.AgentCatalogView.as_view(), name="agent-catalog"),
    path("settings/", api.SettingsView.as_view(), name="agent-settings"),
    path("usage/", api.UsageView.as_view(), name="agent-usage"),
]
