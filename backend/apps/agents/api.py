"""Agent API (/api/v1/agent/). Views validate input and call services; shapes are in presenters.py."""

from __future__ import annotations

import json
from typing import Any

from django.conf import settings
from django.core.handlers.asgi import ASGIRequest
from django.http import StreamingHttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsEmailVerified

from . import engine, services, streaming
from .agents import catalog
from .models import AgentConversation, AgentWorkflow, AgentWorkflowEvent
from .presenters import event_dict, iso, message_dict, workflow_detail, workflow_summary

# Request bodies --------------------------------------------------------------------------------


class ChatSerializer(serializers.Serializer):
    message = serializers.CharField(min_length=1, max_length=4000, trim_whitespace=True)
    conversation_id = serializers.UUIDField(required=False)
    search_profile_id = serializers.UUIDField(required=False)


class SettingsSerializer(serializers.Serializer):
    enabled_agents = serializers.ListField(child=serializers.CharField(max_length=40), max_length=20)
    enabled_sources = serializers.ListField(child=serializers.CharField(max_length=40), max_length=20)
    max_jobs_per_run = serializers.IntegerField(min_value=1, max_value=200)
    min_match_score = serializers.IntegerField(min_value=0, max_value=100)
    max_shortlist = serializers.IntegerField(min_value=1, max_value=50)
    llm_explanations_enabled = serializers.BooleanField()
    daily_token_budget = serializers.IntegerField(min_value=0, max_value=10_000_000)
    concurrency = serializers.IntegerField(min_value=1, max_value=8)
    # Optional so older clients can still PUT the full body they know.
    max_tailored_resumes = serializers.IntegerField(min_value=0, max_value=10, required=False)
    max_applications_per_workflow = serializers.IntegerField(min_value=0, max_value=10, required=False)


class AfterSerializer(serializers.Serializer):
    after = serializers.IntegerField(required=False, min_value=0, default=0)


class UsageQuerySerializer(serializers.Serializer):
    days = serializers.IntegerField(required=False, min_value=1, max_value=90, default=7)


# Chat and conversations ------------------------------------------------------------------------


class ChatView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerified]
    throttle_scope = "agent_chat"

    @extend_schema(request=ChatSerializer, responses={202: dict, 200: dict})
    def post(self, request: Request) -> Response:
        data = ChatSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        body, code = services.chat(
            request.user,
            message=v["message"],
            conversation_id=v.get("conversation_id"),
            search_profile_id=v.get("search_profile_id"),
        )
        return Response(body, status=code)


class ConversationListView(generics.ListAPIView):
    def get_queryset(self):  # type: ignore[no-untyped-def]
        return AgentConversation.objects.for_user(self.request.user).order_by("-last_message_at")

    @extend_schema(responses={200: dict})
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.get_queryset())
        rows = [
            {
                "id": str(c.pk),
                "title": c.title,
                "last_message_at": iso(c.last_message_at),
                "created_at": iso(c.created_at),
            }
            for c in page or []
        ]
        return self.get_paginated_response(rows)


class ConversationDetailView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request, conversation_id: str) -> Response:
        conv = services.get_conversation(request.user, conversation_id)
        return Response(
            {
                "id": str(conv.pk),
                "title": conv.title,
                "messages": [message_dict(m) for m in conv.messages.order_by("created_at")],
                "created_at": iso(conv.created_at),
            }
        )


# Workflows and tasks ---------------------------------------------------------------------------


class WorkflowListView(generics.ListAPIView):
    def get_queryset(self):  # type: ignore[no-untyped-def]
        return AgentWorkflow.objects.for_user(self.request.user).order_by("-created_at")

    @extend_schema(responses={200: dict})
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([workflow_summary(w) for w in page or []])


class WorkflowDetailView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request, workflow_id: str) -> Response:
        return Response(workflow_detail(services.get_workflow(request.user, workflow_id)))


class WorkflowCancelView(APIView):
    @extend_schema(request=None, responses={200: dict})
    def post(self, request: Request, workflow_id: str) -> Response:
        return Response(workflow_detail(engine.cancel_workflow(request.user, workflow_id)))


class TaskRetryView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerified]

    @extend_schema(request=None, responses={200: dict})
    def post(self, request: Request, task_id: str) -> Response:
        return Response(workflow_detail(engine.retry_task(request.user, task_id)))


class WorkflowEventsView(APIView):
    @extend_schema(parameters=[OpenApiParameter("after", int)], responses={200: dict})
    def get(self, request: Request, workflow_id: str) -> Response:
        wf = services.get_workflow(request.user, workflow_id)
        params = AfterSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        after = params.validated_data["after"]
        rows = list(
            AgentWorkflowEvent.objects.filter(workflow=wf, sequence__gt=after).order_by("sequence")[: streaming.BATCH]
        )
        wf.refresh_from_db(fields=["status"])
        return Response(
            {
                "events": [event_dict(e) for e in rows],
                "next_after": rows[-1].sequence if rows else after,
                "workflow_status": wf.status,
            }
        )


class EventStreamRenderer(BaseRenderer):
    media_type = "text/event-stream"
    format = "sse"
    charset = "utf-8"

    def render(self, data: Any, accepted_media_type: str | None = None, renderer_context: Any = None) -> bytes:
        return data if isinstance(data, bytes) else json.dumps(data, default=str).encode()


class WorkflowStreamView(APIView):
    renderer_classes = [JSONRenderer, EventStreamRenderer]

    @extend_schema(parameters=[OpenApiParameter("after", int)], responses={200: str})
    def get(self, request: Request, workflow_id: str) -> StreamingHttpResponse:
        wf = services.get_workflow(request.user, workflow_id)
        params = AfterSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        after = params.validated_data["after"]
        last_id = request.headers.get("Last-Event-ID", "")
        if last_id.isdigit():
            after = max(after, int(last_id))
        stream: Any
        if isinstance(request._request, ASGIRequest):
            stream = streaming.async_stream(wf.pk, after)
        else:
            stream = streaming.sync_stream(wf.pk, after, max_lifetime_s=settings.AGENT_SSE_WSGI_MAX_SECONDS)
        response = StreamingHttpResponse(stream, content_type="text/event-stream; charset=utf-8")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response


# Activity, catalog, settings, usage ------------------------------------------------------------


class ActivityView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response(services.activity(request.user))


class AgentCatalogView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response(catalog(services.get_settings(request.user).enabled_agents))


class SettingsView(APIView):
    @extend_schema(responses={200: SettingsSerializer})
    def get(self, request: Request) -> Response:
        return Response(services.settings_dict(services.get_settings(request.user)))

    @extend_schema(request=SettingsSerializer, responses={200: SettingsSerializer})
    def put(self, request: Request) -> Response:
        data = SettingsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = services.update_settings(request.user, dict(data.validated_data))
        return Response(services.settings_dict(row))


class UsageView(APIView):
    @extend_schema(parameters=[OpenApiParameter("days", int)], responses={200: dict})
    def get(self, request: Request) -> Response:
        params = UsageQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        return Response(services.usage(request.user, params.validated_data["days"]))
