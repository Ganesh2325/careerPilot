from __future__ import annotations

from typing import Any

from django.db import IntegrityError
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.core.exceptions import DomainError
from apps.profiles.models import ExperienceLevel

from . import services
from .models import (
    AutomationScope,
    CareerSearchProfile,
    CompanyPreference,
    CompanyPreferenceKind,
    EmploymentType,
    WorkMode,
)


def string_list(max_items: int = 30, max_length: int = 100, **kwargs: Any) -> serializers.ListField:
    return serializers.ListField(
        child=serializers.CharField(max_length=max_length, trim_whitespace=True),
        max_length=max_items,
        required=False,
        **kwargs,
    )


def choice_list(choices: Any) -> serializers.ListField:
    return serializers.ListField(child=serializers.ChoiceField(choices=choices), max_length=10, required=False)


class CareerSearchProfileSerializer(serializers.ModelSerializer):
    target_titles = string_list(min_length=1)
    alternative_titles = string_list()
    locations = string_list()
    countries = string_list(20, 60)
    work_modes = choice_list(WorkMode.choices)
    employment_types = choice_list(EmploymentType.choices)
    experience_levels = choice_list(ExperienceLevel.choices)
    industries = string_list()
    company_categories = string_list()
    required_skills = string_list(50, 80)
    optional_skills = string_list(50, 80)
    excluded_technologies = string_list(50, 80)
    salary_currency = serializers.RegexField(r"^[A-Z]{3}$", required=False, allow_blank=True)
    max_applications_per_run = serializers.IntegerField(min_value=1, max_value=50, required=False)
    posting_freshness_days = serializers.IntegerField(min_value=1, max_value=90, required=False, allow_null=True)

    class Meta:
        model = CareerSearchProfile
        exclude = ["owner"]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {
            "min_salary": {"help_text": "Annual amount in salary_currency."},
            "preferred_salary": {"help_text": "Annual amount in salary_currency."},
        }

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        low = attrs.get("min_salary", getattr(self.instance, "min_salary", None))
        high = attrs.get("preferred_salary", getattr(self.instance, "preferred_salary", None))
        if low is not None and high is not None and high < low:
            raise serializers.ValidationError({"preferred_salary": "Must be at least the minimum salary."})
        if (low is not None or high is not None) and not attrs.get(
            "salary_currency", getattr(self.instance, "salary_currency", "")
        ):
            raise serializers.ValidationError({"salary_currency": "Required when a salary is set."})
        for key in ("target_titles", "required_skills", "optional_skills", "excluded_technologies"):
            if key in attrs:
                attrs[key] = list(dict.fromkeys(v for v in attrs[key] if v))
        return attrs


class OwnedViewSetMixin:
    request: Request

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return self.queryset.for_user(self.request.user)  # type: ignore[attr-defined]


class CareerSearchProfileViewSet(OwnedViewSetMixin, viewsets.ModelViewSet):
    serializer_class = CareerSearchProfileSerializer
    queryset = CareerSearchProfile.objects.all()

    def perform_create(self, serializer: CareerSearchProfileSerializer) -> None:
        serializer.instance = self._save(None, serializer.validated_data)

    def perform_update(self, serializer: CareerSearchProfileSerializer) -> None:
        serializer.instance = self._save(serializer.instance, serializer.validated_data)

    def _save(self, instance: CareerSearchProfile | None, data: dict[str, Any]) -> CareerSearchProfile:
        try:
            return services.save_search_profile(self.request.user, instance, dict(data))
        except IntegrityError as exc:
            raise DomainError(
                "duplicate_name", "You already have a search profile with this name.", status_code=409
            ) from exc

    def perform_destroy(self, instance: CareerSearchProfile) -> None:
        record("preferences.search_profile_deleted", actor=self.request.user, target=instance)
        instance.delete()


class CompanyPreferenceSerializer(serializers.ModelSerializer):
    search_profile = serializers.PrimaryKeyRelatedField(
        queryset=CareerSearchProfile.objects.none(), required=False, allow_null=True
    )

    class Meta:
        model = CompanyPreference
        fields = ["id", "search_profile", "kind", "name", "reason", "created_at"]
        read_only_fields = ["id", "created_at"]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None:
            # Only the user's own search profiles can be referenced.
            self.fields["search_profile"].queryset = CareerSearchProfile.objects.for_user(request.user)


class CompanyPreferenceViewSet(
    OwnedViewSetMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = CompanyPreferenceSerializer
    queryset = CompanyPreference.objects.all()

    def get_queryset(self):  # type: ignore[no-untyped-def]
        queryset = super().get_queryset()
        kind = self.request.query_params.get("kind")
        if kind in CompanyPreferenceKind.values:
            queryset = queryset.filter(kind=kind)
        return queryset

    def perform_create(self, serializer: CompanyPreferenceSerializer) -> None:
        name = serializer.validated_data["name"]
        normalized = services.normalize_company(name)
        # Checked explicitly because a NULL search_profile is not covered by the unique constraint.
        if (
            CompanyPreference.objects.for_user(self.request.user)
            .filter(
                search_profile=serializer.validated_data.get("search_profile"),
                kind=serializer.validated_data["kind"],
                normalized_name=normalized,
            )
            .exists()
        ):
            raise DomainError("duplicate_company", "This company is already in the list.", status_code=409)
        try:
            serializer.save(owner=self.request.user, normalized_name=normalized)
        except IntegrityError as exc:
            raise DomainError("duplicate_company", "This company is already in the list.", status_code=409) from exc


class AutomationPermissionSerializer(serializers.Serializer):
    scope = serializers.ChoiceField(choices=AutomationScope.choices)
    granted = serializers.BooleanField()


AutomationPermissionList = inline_serializer(
    "AutomationPermission",
    {
        "scope": serializers.CharField(),
        "description": serializers.CharField(),
        "granted": serializers.BooleanField(),
        "available": serializers.BooleanField(),
        "granted_at": serializers.DateTimeField(allow_null=True),
        "revoked_at": serializers.DateTimeField(allow_null=True),
    },
    many=True,
)


class AutomationPermissionView(APIView):
    @extend_schema(responses={200: AutomationPermissionList})
    def get(self, request: Request) -> Response:
        return Response(services.automation_permissions(request.user))

    @extend_schema(request=AutomationPermissionSerializer, responses={200: AutomationPermissionList})
    def put(self, request: Request) -> Response:
        data = AutomationPermissionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.set_automation_permission(request.user, **data.validated_data)
        return Response(services.automation_permissions(request.user))


class DisableAutomationView(APIView):
    @extend_schema(request=None, responses={200: AutomationPermissionList})
    def post(self, request: Request) -> Response:
        services.revoke_all_automation(request.user)
        return Response(services.automation_permissions(request.user), status=status.HTTP_200_OK)
