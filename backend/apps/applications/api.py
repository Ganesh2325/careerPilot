"""/api/v1/applications/. Every view is owner-scoped; other users' ids answer 404."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any

from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.renderers import JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsEmailVerified
from apps.audit.services import record
from apps.core.exceptions import DomainError
from apps.core.pagination import DefaultPagination
from apps.resumes.generation_api import IgnoreFormatNegotiation
from apps.resumes.rendering import DOCX_MIME, PDF_MIME, layout_letter, render_letter_docx, render_pdf

from . import listing, preparation, presenters, services, state
from .cover_letter import LENGTHS, MAX_LETTER_CHARS, TONES
from .models import JobApplication
from .questions import FIELD_TYPES


class CreateSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()


class UpdateSerializer(serializers.Serializer):
    user_notes = serializers.CharField(max_length=5000, allow_blank=True, required=False)
    next_followup_at = serializers.DateTimeField(required=False, allow_null=True)


class OptionsSerializer(serializers.Serializer):
    tone = serializers.ChoiceField(choices=TONES, required=False)
    length = serializers.ChoiceField(choices=LENGTHS, required=False)


class AnswerSerializer(serializers.Serializer):
    question_id = serializers.UUIDField()
    text = serializers.CharField(max_length=5000, allow_blank=True)
    confirm = serializers.BooleanField(default=False)


class AnswersSerializer(serializers.Serializer):
    answers = serializers.ListField(child=AnswerSerializer(), max_length=services.MAX_QUESTIONS)


class QuestionSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=500)
    field_type = serializers.ChoiceField(choices=FIELD_TYPES)
    required = serializers.BooleanField()
    options = serializers.ListField(child=serializers.CharField(max_length=200), max_length=50, required=False)


class CoverLetterSerializer(OptionsSerializer):
    text = serializers.CharField(max_length=MAX_LETTER_CHARS, required=False)
    regenerate = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if bool(attrs.get("text")) == bool(attrs.get("regenerate")):
            raise serializers.ValidationError("Send either text or regenerate.")
        return attrs


class ApproveSerializer(serializers.Serializer):
    checksum = serializers.CharField(max_length=64)


class RelinkSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")


class MarkSubmittedSerializer(serializers.Serializer):
    confirmation_reference = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")
    already_submitted = serializers.BooleanField(required=False, default=False)


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=state.STATUSES)
    note = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")


class ListQuerySerializer(serializers.Serializer):
    status = serializers.CharField(max_length=400, required=False)
    q = serializers.CharField(max_length=200, required=False)
    location = serializers.CharField(max_length=200, required=False)
    source = serializers.CharField(max_length=40, required=False)
    min_score = serializers.IntegerField(min_value=0, max_value=100, required=False)
    created_after = serializers.DateField(required=False)

    def validate_status(self, value: str) -> list[str]:
        wanted = [v.strip() for v in value.split(",") if v.strip()]
        if set(wanted) - set(state.STATUSES):
            raise serializers.ValidationError("Unknown status.")
        return wanted


class ExportQuerySerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=["pdf", "docx"], default="pdf")


def _valid(serializer_class: type[serializers.Serializer], data: Any) -> dict[str, Any]:
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)


def _detail(user: Any, application_id: Any, code: int = status.HTTP_200_OK) -> Response:
    application = services.get_application(user, application_id)
    if preparation.is_stale(application):  # local mode has no beat
        preparation.recover(application)
        application = services.get_application(user, application_id)
    application = services.refresh(application)
    return Response(presenters.detail(application), status=code)


class _Base(APIView):
    permission_classes = [*APIView.permission_classes, IsEmailVerified]


class ApplicationListView(_Base):
    @extend_schema(parameters=[ListQuerySerializer], responses={200: dict})
    def get(self, request: Request) -> Response:
        query = _valid(ListQuerySerializer, request.query_params)
        preparation.recover_stale(request.user)
        services.sync_approvals(request.user)
        rows = JobApplication.objects.for_user(request.user)
        if query.get("status"):
            rows = rows.filter(status__in=query["status"])
        if query.get("q"):
            rows = rows.filter(Q(company_name__icontains=query["q"]) | Q(job_title__icontains=query["q"]))
        if query.get("location"):
            rows = rows.filter(location_text__icontains=query["location"])
        if query.get("source"):
            rows = rows.filter(source=query["source"])
        if query.get("min_score") is not None:
            rows = rows.filter(match_score__gte=query["min_score"])
        if query.get("created_after"):
            start = timezone.make_aware(datetime.combine(query["created_after"], time.min))
            rows = rows.filter(created_at__gte=start)
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(rows.order_by("-created_at", "pk"), request, view=self)
        return paginator.get_paginated_response([presenters.summary(a) for a in page])

    @extend_schema(request=CreateSerializer, responses={201: dict, 200: dict})
    def post(self, request: Request) -> Response:
        data = _valid(CreateSerializer, request.data)
        application, created = services.create_application(request.user, data["job_id"])
        return _detail(request.user, application.pk, status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class MetricsView(_Base):
    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        services.sync_approvals(request.user)
        counts = dict.fromkeys(state.STATUSES, 0)
        rows = JobApplication.objects.for_user(request.user).values("status").annotate(n=Count("id")).order_by()
        counts.update({r["status"]: r["n"] for r in rows})
        return Response({"counts": counts, "total": sum(counts.values())})


class ApplicationDetailView(_Base):
    @extend_schema(responses={200: dict})
    def get(self, request: Request, application_id: Any) -> Response:
        return _detail(request.user, application_id)

    @extend_schema(request=UpdateSerializer, responses={200: dict})
    def patch(self, request: Request, application_id: Any) -> Response:
        services.update_details(request.user, application_id, _valid(UpdateSerializer, request.data))
        return _detail(request.user, application_id)

    @extend_schema(responses={204: None})
    def delete(self, request: Request, application_id: Any) -> Response:
        services.delete_application(request.user, application_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ActionView(_Base):
    """POST actions that answer with the updated application."""

    serializer_class: type[serializers.Serializer] = serializers.Serializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        raise NotImplementedError

    @extend_schema(responses={200: dict})
    def post(self, request: Request, application_id: Any) -> Response:
        services.get_application(request.user, application_id)  # 404 before validating the body
        self.perform(request.user, application_id, _valid(self.serializer_class, request.data))
        return _detail(request.user, application_id)


class PrepareView(ActionView):
    serializer_class = OptionsSerializer
    throttle_scope = "resume_tailor"

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        preparation.request_preparation(user, application_id, tone=data.get("tone"), length=data.get("length"))


class AnswersView(ActionView):
    serializer_class = AnswersSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.save_answers(user, application_id, data["answers"])


class QuestionsView(ActionView):
    serializer_class = QuestionSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.add_question(user, application_id, data)


class QuestionDetailView(_Base):
    @extend_schema(responses={200: dict})
    def delete(self, request: Request, application_id: Any, question_id: Any) -> Response:
        services.delete_question(request.user, application_id, question_id)
        return _detail(request.user, application_id)


class CoverLetterView(ActionView):
    serializer_class = CoverLetterSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        if data.get("regenerate"):
            preparation.regenerate_cover_letter(user, application_id, tone=data.get("tone"), length=data.get("length"))
        else:
            services.edit_cover_letter(user, application_id, data["text"])


class ApproveView(ActionView):
    serializer_class = ApproveSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.approve(user, application_id, data["checksum"])


class RevokeApprovalView(ActionView):
    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.revoke_approval(user, application_id)


class WithdrawView(ActionView):
    serializer_class = ReasonSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.withdraw(user, application_id, data["reason"])


class MarkSubmittedView(ActionView):
    serializer_class = MarkSubmittedSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.mark_submitted(
            user, application_id, data["confirmation_reference"], already_submitted=data["already_submitted"]
        )


class ConfirmSeparateView(ActionView):
    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.confirm_separate(user, application_id)


class StatusView(ActionView):
    serializer_class = StatusSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        services.update_status(user, application_id, data["status"], data["note"])


class RelinkView(ActionView):
    serializer_class = RelinkSerializer

    def perform(self, user: Any, application_id: Any, data: dict[str, Any]) -> None:
        listing.relink(user, application_id, data["job_id"])


class CoverLetterExportView(_Base):
    content_negotiation_class = IgnoreFormatNegotiation
    renderer_classes = [JSONRenderer]

    @extend_schema(
        parameters=[OpenApiParameter("format", str, enum=["pdf", "docx"])],
        responses={(200, "application/octet-stream"): bytes},
    )
    def get(self, request: Request, application_id: Any) -> HttpResponse:
        application = services.get_application(request.user, application_id)
        fmt = _valid(ExportQuerySerializer, request.query_params)["format"]
        letter = services.latest_letter(application)
        if letter is None:
            raise DomainError("no_cover_letter", "There is no cover letter yet.", status_code=404)
        title = f"Cover letter {application.reference}"
        if fmt == "pdf":
            data, mime = render_pdf(layout_letter(letter.text), title=title), PDF_MIME
        else:
            data, mime = render_letter_docx(letter.text, title=title), DOCX_MIME
        record("applications.cover_letter_exported", actor=request.user, target=application, format=fmt)
        response = HttpResponse(data, content_type=mime)
        response["Content-Disposition"] = f'attachment; filename="cover-letter-{application.reference}.{fmt}"'
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
