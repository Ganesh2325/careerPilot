"""Resume tailoring API (/api/v1/resumes/): master document, tailoring, generations, exports.

Views validate input and call ``generation.py``; response shapes are in ``presenters.py``.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Count, Q
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers, status
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsEmailVerified

from . import generation as service
from .models import GenerationStatus
from .presenters import generation_detail, generation_summary
from .rendering import PAGE_SIZES


class TailorSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    page_limit = serializers.IntegerField(min_value=1, max_value=4, required=False)
    page_size = serializers.ChoiceField(choices=list(PAGE_SIZES), required=False)
    force = serializers.BooleanField(required=False, default=False)


class ExportQuerySerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=list(service.EXPORT_FORMATS), default="pdf")


class GenerationFilterSerializer(serializers.Serializer):
    job_id = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(choices=GenerationStatus.values, required=False)
    accepted = serializers.BooleanField(required=False, allow_null=True, default=None)


class IgnoreFormatNegotiation(DefaultContentNegotiation):
    """``?format=pdf|docx`` selects the export file type here, not a DRF renderer."""

    def select_renderer(
        self, request: Request, renderers: list[BaseRenderer], format_suffix: str | None = None
    ) -> tuple[BaseRenderer, str]:
        renderer = renderers[0]
        return renderer, renderer.media_type


def _attachment(data: bytes, mime: str, filename: str) -> HttpResponse:
    response = HttpResponse(data, content_type=mime)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Content-Length"] = str(len(data))
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _export_format(request: Request) -> str:
    query = ExportQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    return str(query.validated_data["format"])


_FORMAT = OpenApiParameter("format", str, enum=list(service.EXPORT_FORMATS))


class MasterDocumentView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response(service.master_document(request.user))


class MasterDocumentExportView(APIView):
    content_negotiation_class = IgnoreFormatNegotiation
    renderer_classes = [JSONRenderer]

    @extend_schema(parameters=[_FORMAT], responses={(200, "application/octet-stream"): bytes})
    def get(self, request: Request) -> HttpResponse:
        data, mime, filename = service.export_master(request.user, _export_format(request))
        return _attachment(data, mime, filename)


class TailorView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerified]
    throttle_scope = "resume_tailor"

    @extend_schema(request=TailorSerializer, responses={202: dict, 200: dict})
    def post(self, request: Request) -> Response:
        body = TailorSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        v = body.validated_data
        generation, created = service.request_tailoring(
            request.user,
            job_id=v["job_id"],
            page_limit=v.get("page_limit"),
            page_size=v.get("page_size"),
            force=v["force"],
        )
        generation.refresh_from_db()  # in eager mode the task has already run after commit
        return Response(
            generation_detail(generation), status=status.HTTP_202_ACCEPTED if created else status.HTTP_200_OK
        )


class GenerationListView(generics.ListAPIView):
    def get_queryset(self):  # type: ignore[no-untyped-def]
        query = GenerationFilterSerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        f = query.validated_data
        qs = service.generations_for(self.request.user).annotate(
            active_changes=Count("changes", filter=Q(changes__reverted=False))
        )
        if f.get("job_id"):
            qs = qs.filter(job_id=f["job_id"])
        if f.get("status"):
            qs = qs.filter(status=f["status"])
        if f.get("accepted") is not None:
            qs = qs.filter(accepted_at__isnull=not f["accepted"])
        return qs.order_by("-created_at")

    @extend_schema(
        parameters=[
            OpenApiParameter("job_id", str),
            OpenApiParameter("status", str, enum=GenerationStatus.values),
            OpenApiParameter("accepted", bool),
        ],
        responses={200: dict},
    )
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([generation_summary(g) for g in page or []])


class GenerationDetailView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request, generation_id: str) -> Response:
        return Response(generation_detail(service.get_generation(request.user, generation_id)))

    @extend_schema(responses={204: None})
    def delete(self, request: Request, generation_id: str) -> Response:
        service.delete_generation(request.user, generation_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChangeRevertView(APIView):
    reverted = True

    @extend_schema(request=None, responses={200: dict})
    def post(self, request: Request, generation_id: str, change_id: str) -> Response:
        generation = service.set_change_reverted(request.user, generation_id, change_id, reverted=self.reverted)
        return Response(generation_detail(generation))


class ChangeRestoreView(ChangeRevertView):
    reverted = False


class GenerationAcceptView(APIView):
    @extend_schema(request=None, responses={200: dict})
    def post(self, request: Request, generation_id: str) -> Response:
        return Response(generation_detail(service.accept_generation(request.user, generation_id)))


class GenerationExportView(APIView):
    content_negotiation_class = IgnoreFormatNegotiation
    renderer_classes = [JSONRenderer]

    @extend_schema(parameters=[_FORMAT], responses={(200, "application/octet-stream"): bytes})
    def get(self, request: Request, generation_id: str) -> HttpResponse:
        data, mime, filename = service.export_generation(request.user, generation_id, _export_format(request))
        return _attachment(data, mime, filename)
