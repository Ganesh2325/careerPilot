from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.pagination import DefaultPagination

from . import services
from .models import (
    ONBOARDING_STEPS,
    CandidateProfile,
    FactStatus,
    FactType,
    ProfileVersion,
    VerifiedProfessionalFact,
)
from .onboarding import missing_by_step


class CandidateProfileSerializer(serializers.ModelSerializer):
    onboarding_completed = serializers.SerializerMethodField()

    class Meta:
        model = CandidateProfile
        fields = [
            "headline",
            "location",
            "phone",
            "experience_level",
            "experience_level_source",
            "experience_level_reason",
            "resume_page_limit",
            "onboarding_step",
            "onboarding_completed",
            "current_version",
            "updated_at",
        ]
        read_only_fields = [
            "experience_level_source",
            "experience_level_reason",
            "onboarding_step",
            "onboarding_completed",
            "current_version",
            "updated_at",
        ]
        extra_kwargs = {"resume_page_limit": {"min_value": 1, "max_value": 4}}

    def get_onboarding_completed(self, obj: CandidateProfile) -> bool:
        return obj.onboarding_completed_at is not None


class OnboardingSerializer(serializers.Serializer):
    step = serializers.IntegerField(min_value=1, max_value=ONBOARDING_STEPS, required=False)
    completed = serializers.BooleanField(required=False)


class FactSerializer(serializers.ModelSerializer):
    class Meta:
        model = VerifiedProfessionalFact
        fields = [
            "id",
            "fact_type",
            "status",
            "origin",
            "payload",
            "source_resume_version",
            "source_span",
            "issues",
            "verified_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class FactCreateSerializer(serializers.Serializer):
    fact_type = serializers.ChoiceField(choices=FactType.choices)
    payload = serializers.JSONField()


class FactUpdateSerializer(serializers.Serializer):
    payload = serializers.JSONField()


class ReviewSerializer(serializers.Serializer):
    verify = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=500)
    reject = serializers.ListField(child=serializers.UUIDField(), required=False, default=list, max_length=500)


class ProfileVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProfileVersion
        fields = ["version", "reason", "created_at", "snapshot"]


class ProfileView(APIView):
    @extend_schema(responses={200: CandidateProfileSerializer})
    def get(self, request: Request) -> Response:
        return Response(CandidateProfileSerializer(services.get_profile(request.user)).data)

    @extend_schema(request=CandidateProfileSerializer, responses={200: CandidateProfileSerializer})
    def patch(self, request: Request) -> Response:
        serializer = CandidateProfileSerializer(services.get_profile(request.user), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        profile = services.update_profile(request.user, serializer.validated_data)
        return Response(CandidateProfileSerializer(profile).data)


class OnboardingView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response({"missing": missing_by_step(request.user)})

    @extend_schema(request=OnboardingSerializer, responses={200: CandidateProfileSerializer})
    def patch(self, request: Request) -> Response:
        data = OnboardingSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if data.validated_data.get("completed"):
            missing = {step: items for step, items in missing_by_step(request.user).items() if items}
            if missing:
                raise DomainError(
                    "onboarding_incomplete",
                    "Fill in the required details before finishing.",
                    status_code=422,
                    details=missing,
                )
        profile = services.update_onboarding(
            request.user, step=data.validated_data.get("step"), completed=data.validated_data.get("completed")
        )
        return Response(CandidateProfileSerializer(profile).data)


class FactListView(APIView):
    @extend_schema(
        parameters=[
            OpenApiParameter("status", enum=FactStatus.values),
            OpenApiParameter("fact_type", enum=FactType.values),
        ],
        responses={200: FactSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        queryset = VerifiedProfessionalFact.objects.for_user(request.user).alive()
        for param, choices in (("status", FactStatus.values), ("fact_type", FactType.values)):
            value = request.query_params.get(param)
            if value:
                if value not in choices:
                    raise DomainError("invalid_filter", f"Unknown {param}: {value}.")
                queryset = queryset.filter(**{param: value})
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(FactSerializer(page, many=True).data)

    @extend_schema(request=FactCreateSerializer, responses={201: FactSerializer})
    def post(self, request: Request) -> Response:
        data = FactCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        fact = services.create_fact(request.user, **data.validated_data)
        return Response(FactSerializer(fact).data, status=status.HTTP_201_CREATED)


class FactDetailView(APIView):
    @extend_schema(responses={200: FactSerializer})
    def get(self, request: Request, fact_id: str) -> Response:
        return Response(FactSerializer(services.get_fact(request.user, fact_id)).data)

    @extend_schema(request=FactUpdateSerializer, responses={200: FactSerializer})
    def patch(self, request: Request, fact_id: str) -> Response:
        data = FactUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        fact = services.update_fact(request.user, fact_id, payload=data.validated_data["payload"])
        return Response(FactSerializer(fact).data)

    @extend_schema(responses={204: None})
    def delete(self, request: Request, fact_id: str) -> Response:
        services.delete_fact(request.user, fact_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FactReviewView(APIView):
    @extend_schema(
        request=ReviewSerializer,
        responses={
            200: inline_serializer(
                "ReviewResult",
                {
                    "verified": serializers.IntegerField(),
                    "rejected": serializers.IntegerField(),
                    "needs_edit": serializers.DictField(),
                },
            )
        },
    )
    def post(self, request: Request) -> Response:
        data = ReviewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(services.review_facts(request.user, **data.validated_data))


class ProfileVersionListView(APIView):
    @extend_schema(responses={200: ProfileVersionSerializer(many=True)})
    def get(self, request: Request) -> Response:
        versions = ProfileVersion.objects.for_user(request.user)
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(versions, request, view=self)
        return paginator.get_paginated_response(ProfileVersionSerializer(page, many=True).data)
