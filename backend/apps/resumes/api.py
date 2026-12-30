from __future__ import annotations

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, HttpResponseRedirect
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.core.exceptions import DomainError

from . import services
from .models import Resume, ResumeVersion


class ResumeVersionSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ResumeVersion
        fields = [
            "id",
            "version_number",
            "kind",
            "original_filename",
            "content_type",
            "size_bytes",
            "scan_status",
            "extraction_status",
            "extraction_error_code",
            "extraction_warnings",
            "page_count",
            "facts_imported",
            "extracted_at",
            "created_at",
        ]


class ResumeVersionDetailSerializer(ResumeVersionSummarySerializer):
    resume = serializers.UUIDField(source="resume_id")

    class Meta(ResumeVersionSummarySerializer.Meta):
        fields = [
            *ResumeVersionSummarySerializer.Meta.fields,
            "resume",
            "extractor_version",
            "extracted_text",
            "extraction_result",
        ]


class ResumeSerializer(serializers.ModelSerializer):
    latest_version = serializers.SerializerMethodField()
    job_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Resume
        fields = ["id", "title", "is_master", "kind", "job_id", "created_at", "updated_at", "latest_version"]

    def get_latest_version(self, obj: Resume) -> dict | None:  # type: ignore[type-arg]
        versions = list(obj.versions.all())
        return ResumeVersionSummarySerializer(versions[0]).data if versions else None


class ResumeDetailSerializer(ResumeSerializer):
    versions = ResumeVersionSummarySerializer(many=True, read_only=True)

    class Meta(ResumeSerializer.Meta):
        fields = [*ResumeSerializer.Meta.fields, "versions"]


class UploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    resume_id = serializers.UUIDField(required=False)


class ResumeUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120, required=False)
    is_master = serializers.BooleanField(required=False)


class ResumeUploadView(APIView):
    parser_classes = [MultiPartParser]
    throttle_scope = "upload"

    @extend_schema(
        request={"multipart/form-data": UploadSerializer},
        responses={201: ResumeVersionSummarySerializer, 200: ResumeVersionSummarySerializer},
    )
    def post(self, request: Request) -> Response:
        data = UploadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        upload = data.validated_data["file"]
        if upload.size > settings.RESUME_MAX_UPLOAD_BYTES:
            raise DomainError("file_too_large", "The file is larger than the upload limit.", status_code=413)
        version, created = services.upload_resume(
            request.user,
            data=upload.read(),
            filename=upload.name or "resume",
            resume_id=data.validated_data.get("resume_id"),
        )
        version.refresh_from_db()
        body = ResumeVersionSummarySerializer(version).data
        body["resume"] = str(version.resume_id)
        body["duplicate"] = not created
        return Response(body, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ResumeListView(APIView):
    @extend_schema(responses={200: ResumeSerializer(many=True)})
    def get(self, request: Request) -> Response:
        resumes = Resume.objects.for_user(request.user).alive().prefetch_related("versions")
        return Response(ResumeSerializer(resumes, many=True).data)


class ResumeDetailView(APIView):
    @extend_schema(responses={200: ResumeDetailSerializer})
    def get(self, request: Request, resume_id: str) -> Response:
        return Response(ResumeDetailSerializer(services.get_resume(request.user, resume_id)).data)

    @extend_schema(request=ResumeUpdateSerializer, responses={200: ResumeDetailSerializer})
    def patch(self, request: Request, resume_id: str) -> Response:
        data = ResumeUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        resume = services.update_resume(request.user, resume_id, **data.validated_data)
        return Response(ResumeDetailSerializer(resume).data)

    @extend_schema(parameters=[OpenApiParameter("permanent", bool)], responses={204: None})
    def delete(self, request: Request, resume_id: str) -> Response:
        permanent = request.query_params.get("permanent", "").lower() in {"1", "true"}
        services.delete_resume(request.user, resume_id, permanent=permanent)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResumeVersionDetailView(APIView):
    @extend_schema(responses={200: ResumeVersionDetailSerializer})
    def get(self, request: Request, version_id: str) -> Response:
        return Response(ResumeVersionDetailSerializer(services.get_version(request.user, version_id)).data)


class ResumeVersionExtractView(APIView):
    @extend_schema(request=None, responses={202: ResumeVersionSummarySerializer})
    def post(self, request: Request, version_id: str) -> Response:
        version = services.request_reextraction(request.user, version_id)
        version.refresh_from_db()
        return Response(ResumeVersionSummarySerializer(version).data, status=status.HTTP_202_ACCEPTED)


class ResumeVersionFileView(APIView):
    @extend_schema(responses={(200, "application/octet-stream"): bytes, 302: None})
    def get(self, request: Request, version_id: str):  # type: ignore[no-untyped-def]
        version = services.get_version(request.user, version_id)
        record("resume.downloaded", actor=request.user, target=version)
        if settings.STORAGE_BACKEND == "s3":
            return HttpResponseRedirect(default_storage.url(version.storage_key))  # presigned, 5 minutes
        response = FileResponse(
            default_storage.open(version.storage_key, "rb"),
            as_attachment=True,
            filename=version.original_filename,
            content_type=version.content_type,
        )
        response["Cache-Control"] = "private, no-store"
        return response
