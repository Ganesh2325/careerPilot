"""Jobs API (/api/v1/jobs/). Views validate input and call services; responses follow docs/api-reference.md."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any

from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsEmailVerified
from apps.core.exceptions import DomainError

from . import services, sources
from .freshness import assess
from .models import (
    DuplicateDecision,
    JobBoardSubscription,
    JobListing,
    JobSearchRun,
    JobSourceReference,
    ListingStatus,
    UserState,
    WorkMode,
)

ORDERINGS = {
    "-posted_at": [F("posted_at").desc(nulls_last=True), "-first_discovered_at", "-created_at"],
    "-match_score": [F("match_score").desc(nulls_last=True), "-first_discovered_at", "-created_at"],
    "-first_discovered_at": ["-first_discovered_at", "-created_at"],
    "title": ["title", "-first_discovered_at"],
}


# Serializers ---------------------------------------------------------------------------------


class JobListingSerializer(serializers.ModelSerializer):
    experience = serializers.SerializerMethodField()
    salary = serializers.SerializerMethodField()
    source = serializers.SerializerMethodField()
    sources_count = serializers.SerializerMethodField()
    freshness = serializers.SerializerMethodField()
    excluded_company = serializers.SerializerMethodField()
    has_probable_duplicates = serializers.SerializerMethodField()
    match = serializers.SerializerMethodField()

    class Meta:
        model = JobListing
        fields = [
            "id",
            "title",
            "company_name",
            "location_text",
            "work_mode",
            "employment_type",
            "experience",
            "salary",
            "skills",
            "source",
            "sources_count",
            "apply_url",
            "source_url",
            "posted_at",
            "first_discovered_at",
            "last_verified_at",
            "freshness",
            "status",
            "user_state",
            "excluded_company",
            "has_probable_duplicates",
            "match",
            "created_at",
        ]

    def get_experience(self, obj: JobListing) -> dict[str, Any]:
        return {
            "min_years": obj.experience_min_years,
            "max_years": obj.experience_max_years,
            "text": obj.experience_text,
        }

    def get_salary(self, obj: JobListing) -> dict[str, Any] | None:
        if obj.salary_min is None and obj.salary_max is None and not obj.salary_text:
            return None
        return {
            "min": obj.salary_min,
            "max": obj.salary_max,
            "currency": obj.salary_currency,
            "period": obj.salary_period,
            "text": obj.salary_text,
        }

    def get_source(self, obj: JobListing) -> dict[str, Any]:
        name, is_mock = sources.source_label(obj.primary_source_key)
        return {"key": obj.primary_source_key, "name": name, "is_mock": is_mock}

    def get_sources_count(self, obj: JobListing) -> int:
        count = getattr(obj, "sources_count", None)
        return int(count) if count is not None else obj.source_references.count()

    def get_freshness(self, obj: JobListing) -> dict[str, Any]:
        return dict(assess(obj.posted_at, obj.last_verified_at, self.context.get("now") or timezone.now()))

    def get_excluded_company(self, obj: JobListing) -> bool:
        return obj.company_key in self.context.get("excluded_keys", set())

    def get_has_probable_duplicates(self, obj: JobListing) -> bool:
        return bool(getattr(obj, "pending_out", False) or getattr(obj, "pending_in", False))

    def get_match(self, obj: JobListing) -> dict[str, Any] | None:
        """Latest fit estimate (default search profile first). Null until a workflow has evaluated the job."""
        score = getattr(obj, "match_score", None)
        if score is None:
            return None
        computed = getattr(obj, "match_computed_at", None)
        return {
            "score": int(score),
            "category": obj.match_category,  # type: ignore[attr-defined]
            "computed_at": serializers.DateTimeField().to_representation(computed) if computed else None,
        }


class JobDetailSerializer(JobListingSerializer):
    source_references = serializers.SerializerMethodField()
    probable_duplicates = serializers.SerializerMethodField()

    class Meta(JobListingSerializer.Meta):
        fields = [
            *JobListingSerializer.Meta.fields,
            "description_text",
            "rejection_reason",
            "source_references",
            "probable_duplicates",
        ]

    def get_source_references(self, obj: JobListing) -> list[dict[str, Any]]:
        return [
            {
                "source_key": ref.source_key,
                "source_name": sources.source_label(ref.source_key)[0],
                "external_id": ref.external_id,
                "source_url": ref.source_url,
                "fetched_at": serializers.DateTimeField().to_representation(ref.fetched_at),
            }
            for ref in obj.source_references.all()
        ]

    def get_probable_duplicates(self, obj: JobListing) -> list[dict[str, Any]]:
        return services.probable_duplicates(self.context["user"], obj)


def _context(request: Request) -> dict[str, Any]:
    return {
        "user": request.user,
        "now": timezone.now(),
        "excluded_keys": services.excluded_company_keys(request.user),
    }


def detail_response(request: Request, listing: JobListing, *, code: int = 200, **extra: Any) -> Response:
    body = dict(JobDetailSerializer(listing, context=_context(request)).data)
    body.update(extra)
    return Response(body, status=code)


class SourceSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    source_type = serializers.CharField()
    permission_status = serializers.CharField()
    access_method = serializers.CharField()
    docs_url = serializers.CharField(allow_null=True)
    terms_url = serializers.CharField(allow_null=True)
    terms_reviewed_at = serializers.DateField(allow_null=True)
    rate_limit_per_minute = serializers.IntegerField()
    requires_board_token = serializers.BooleanField()
    available = serializers.BooleanField()
    is_mock = serializers.BooleanField()
    setup_hint = serializers.CharField(allow_null=True)


class BoardSubscriptionSerializer(serializers.ModelSerializer):
    board_token = serializers.RegexField(r"^[A-Za-z0-9_.-]{1,100}$", max_length=100)
    company_name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")

    class Meta:
        model = JobBoardSubscription
        fields = ["id", "source_key", "board_token", "company_name", "created_at"]
        read_only_fields = ["id", "created_at"]


class SearchRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobSearchRun
        fields = ["id", "status", "query", "sources", "totals", "started_at", "completed_at", "created_at"]


# Request bodies -------------------------------------------------------------------------------


def _csv(value: str | None, allowed: list[str], name: str) -> list[str]:
    if not value:
        return []
    items = [v.strip() for v in value.split(",") if v.strip()]
    invalid = [v for v in items if v not in allowed]
    if invalid:
        raise DomainError("invalid_filter", f"Unknown {name} value.", details={name: invalid})
    return items


class ListFilterSerializer(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=200)
    company = serializers.CharField(required=False, max_length=200)
    location = serializers.CharField(required=False, max_length=200)
    work_mode = serializers.CharField(required=False, max_length=100)
    source = serializers.CharField(required=False, max_length=40)
    freshness_days = serializers.IntegerField(required=False, min_value=1, max_value=365)
    status = serializers.CharField(required=False, max_length=100)
    user_state = serializers.CharField(required=False, max_length=100)
    include_rejected = serializers.BooleanField(required=False, default=False)
    min_score = serializers.IntegerField(required=False, min_value=0, max_value=100)
    ordering = serializers.ChoiceField(choices=list(ORDERINGS), required=False, default="-first_discovered_at")


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")


class ResolveDuplicateSerializer(serializers.Serializer):
    other_id = serializers.UUIDField()
    decision = serializers.ChoiceField(choices=[DuplicateDecision.DUPLICATE, DuplicateDecision.NOT_DUPLICATE])


class ManualJobSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=300)
    company_name = serializers.CharField(max_length=200)
    location_text = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    work_mode = serializers.ChoiceField(choices=WorkMode.values, required=False)
    description_text = serializers.CharField(max_length=50_000)
    apply_url = serializers.URLField(max_length=2048, required=False, allow_blank=True, default="")
    posted_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_apply_url(self, value: str) -> str:
        if value and not value.lower().startswith(("https://", "http://")):
            raise serializers.ValidationError("Only http and https links are accepted.")
        return value

    def validate_posted_at(self, value: Any) -> Any:
        if value is not None and value > timezone.now() + timedelta(days=1):
            raise serializers.ValidationError("The posting date cannot be in the future.")
        return value


class ImportUrlSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=2048)


class SearchRequestSerializer(serializers.Serializer):
    search_profile_id = serializers.UUIDField(required=False)
    keywords = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=20)
    locations = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=20)
    freshness_days = serializers.IntegerField(required=False, min_value=1, max_value=365)
    sources = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=10)


# Views ---------------------------------------------------------------------------------------


class JobListView(generics.ListAPIView):
    serializer_class = JobListingSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter(name, str)
            for name in ("q", "company", "location", "work_mode", "source", "status", "user_state", "ordering")
        ]
        + [
            OpenApiParameter("freshness_days", int),
            OpenApiParameter("include_rejected", bool),
            OpenApiParameter("min_score", int),
        ]
    )
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)

    def get_serializer_context(self) -> dict[str, Any]:
        return {**super().get_serializer_context(), **_context(self.request)}

    def get_queryset(self):  # type: ignore[no-untyped-def]
        params = ListFilterSerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        f = params.validated_data
        qs = services.listings_for(self.request.user)
        if f.get("q"):
            q = f["q"]
            qs = qs.filter(Q(title__icontains=q) | Q(company_name__icontains=q) | Q(skills_text__icontains=q.lower()))
        if f.get("company"):
            qs = qs.filter(company_name__icontains=f["company"])
        if f.get("location"):
            qs = qs.filter(location_text__icontains=f["location"])
        if modes := _csv(f.get("work_mode"), WorkMode.values, "work_mode"):
            qs = qs.filter(work_mode__in=modes)
        if f.get("source"):
            refs = JobSourceReference.objects.filter(listing=OuterRef("pk"), source_key=f["source"])
            qs = qs.filter(Exists(refs))
        if f.get("freshness_days"):
            # Calendar age in UTC days, as in ai.matching.preferences.
            first_day = timezone.now().astimezone(UTC).date() - timedelta(days=f["freshness_days"])
            qs = qs.filter(posted_at__gte=datetime.combine(first_day, time.min, tzinfo=UTC))
        if statuses := _csv(f.get("status"), ListingStatus.values, "status"):
            qs = qs.filter(status__in=statuses)
        states = _csv(f.get("user_state"), UserState.values, "user_state")
        if states:
            qs = qs.filter(user_state__in=states)
        if not f["include_rejected"] and UserState.REJECTED not in states:
            qs = qs.exclude(user_state=UserState.REJECTED)
        if f.get("min_score") is not None:
            qs = qs.filter(match_score__gte=f["min_score"])
        return qs.order_by(*ORDERINGS[f["ordering"]])


class JobDetailView(APIView):
    @extend_schema(responses={200: JobDetailSerializer})
    def get(self, request: Request, job_id: str) -> Response:
        return detail_response(request, services.get_listing(request.user, job_id))


class JobMatchView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request: Request, job_id: str) -> Response:
        listing = services.get_listing(request.user, job_id)
        match = services.latest_match(request.user, listing)
        if match is None:
            raise DomainError("no_match", "This job has not been evaluated yet.", status_code=status.HTTP_404_NOT_FOUND)
        return Response(match.report)


class JobSaveView(APIView):
    @extend_schema(request=None, responses={200: JobDetailSerializer})
    def post(self, request: Request, job_id: str) -> Response:
        return detail_response(request, services.save_job(request.user, job_id))


class JobUnsaveView(APIView):
    @extend_schema(request=None, responses={200: JobDetailSerializer})
    def post(self, request: Request, job_id: str) -> Response:
        return detail_response(request, services.unsave_job(request.user, job_id))


class JobRejectView(APIView):
    @extend_schema(request=RejectSerializer, responses={200: JobDetailSerializer})
    def post(self, request: Request, job_id: str) -> Response:
        data = RejectSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return detail_response(request, services.reject_job(request.user, job_id, data.validated_data["reason"]))


class JobRestoreView(APIView):
    @extend_schema(request=None, responses={200: JobDetailSerializer})
    def post(self, request: Request, job_id: str) -> Response:
        return detail_response(request, services.restore_job(request.user, job_id))


class JobVerifyView(APIView):
    @extend_schema(request=None, responses={200: JobDetailSerializer})
    def post(self, request: Request, job_id: str) -> Response:
        return detail_response(request, services.verify_job(request.user, job_id))


class JobResolveDuplicateView(APIView):
    @extend_schema(request=ResolveDuplicateSerializer, responses={200: JobDetailSerializer})
    def post(self, request: Request, job_id: str) -> Response:
        data = ResolveDuplicateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        listing = services.resolve_duplicate(
            request.user, job_id, other_id=data.validated_data["other_id"], decision=data.validated_data["decision"]
        )
        return detail_response(request, listing)


class ManualJobView(APIView):
    @extend_schema(request=ManualJobSerializer, responses={201: JobDetailSerializer})
    def post(self, request: Request) -> Response:
        data = ManualJobSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        listing = services.create_manual(request.user, data.validated_data)
        return detail_response(request, services.get_listing(request.user, listing.pk), code=status.HTTP_201_CREATED)


class ImportUrlView(APIView):
    throttle_scope = "jobs_import"

    @extend_schema(request=ImportUrlSerializer, responses={201: JobDetailSerializer, 200: JobDetailSerializer})
    def post(self, request: Request) -> Response:
        data = ImportUrlSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        listing, created = services.import_from_url(request.user, data.validated_data["url"])
        return detail_response(
            request,
            services.get_listing(request.user, listing.pk),
            code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
            duplicate=not created,
        )


class SourceListView(APIView):
    @extend_schema(responses={200: SourceSerializer(many=True)})
    def get(self, request: Request) -> Response:
        registry = sources.get_registry()
        body = []
        for entry in registry.catalog():
            meta = entry.metadata.to_dict()
            body.append(
                {
                    **{k: meta[k] for k in SourceSerializer().fields if k in meta},
                    "available": entry.available,
                }
            )
        return Response(body)


class BoardSubscriptionListView(generics.ListAPIView):
    serializer_class = BoardSubscriptionSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return JobBoardSubscription.objects.for_user(self.request.user).order_by("source_key", "board_token")

    @extend_schema(request=BoardSubscriptionSerializer, responses={201: BoardSubscriptionSerializer})
    def post(self, request: Request) -> Response:
        data = BoardSubscriptionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        sub = services.add_board_subscription(request.user, **data.validated_data)
        return Response(BoardSubscriptionSerializer(sub).data, status=status.HTTP_201_CREATED)


class BoardSubscriptionDetailView(APIView):
    @extend_schema(responses={204: None})
    def delete(self, request: Request, subscription_id: str) -> Response:
        services.delete_board_subscription(request.user, subscription_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SearchView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerified]
    throttle_scope = "jobs_search"

    @extend_schema(request=SearchRequestSerializer, responses={202: SearchRunSerializer})
    def post(self, request: Request) -> Response:
        data = SearchRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        run = services.start_search(
            request.user,
            search_profile_id=v.get("search_profile_id"),
            keywords=v.get("keywords"),
            locations=v.get("locations"),
            freshness_days=v.get("freshness_days"),
            source_keys=v.get("sources"),
        )
        run.refresh_from_db()
        return Response(SearchRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class SearchRunListView(generics.ListAPIView):
    serializer_class = SearchRunSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return JobSearchRun.objects.for_user(self.request.user).order_by("-created_at")


class SearchRunDetailView(APIView):
    @extend_schema(responses={200: SearchRunSerializer})
    def get(self, request: Request, run_id: str) -> Response:
        return Response(SearchRunSerializer(services.get_search_run(request.user, run_id)).data)
