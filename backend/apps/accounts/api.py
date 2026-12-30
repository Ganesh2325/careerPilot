"""Authentication and account endpoints under /api/v1/auth/ and /api/v1/account/."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.files.storage import default_storage
from django.http import FileResponse
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.audit.services import record
from apps.core.exceptions import DomainError

from . import privacy, services
from .authentication import TOKEN_VERSION_CLAIM, issue_tokens
from .models import ConsentPurpose, ConsentRecord, ExportStatus, User, UserDataExportRequest, normalize_email

CSRF_HEADER = "X-CSRF-Protection"


class UserSerializer(serializers.ModelSerializer):
    email_verified = serializers.BooleanField(source="is_email_verified", read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "email_verified", "date_joined"]
        read_only_fields = ["id", "email", "email_verified", "date_joined"]


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)
    full_name = serializers.CharField(max_length=150, allow_blank=True, default="")
    consents = serializers.ListField(child=serializers.ChoiceField(choices=ConsentPurpose.choices), max_length=10)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)


class UidTokenSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)


class PasswordResetConfirmSerializer(UidTokenSerializer):
    new_password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)


TokenResponse = inline_serializer("TokenResponse", {"access": serializers.CharField(), "user": UserSerializer()})
MessageResponse = inline_serializer("MessageResponse", {"detail": serializers.CharField()})


def _password_errors(exc: Any) -> DomainError:
    return DomainError("weak_password", "Password does not meet the requirements.", details=list(exc.messages))


def _token_response(user: User, refresh: RefreshToken, *, status_code: int = 200) -> Response:
    response = Response({"access": str(refresh.access_token), "user": UserSerializer(user).data}, status=status_code)
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        str(refresh),
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=settings.REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )
    return response


def _clear_cookie(response: Response) -> Response:
    response.delete_cookie(
        settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH, samesite=settings.REFRESH_COOKIE_SAMESITE
    )
    return response


def _require_csrf_header(request: Request) -> None:
    # A cross-site page cannot set a custom header without passing a CORS preflight.
    if request.headers.get(CSRF_HEADER) != "1":
        raise DomainError("csrf_header_missing", f"The {CSRF_HEADER} header is required.", status_code=403)


def _handle_refresh_reuse(raw: str) -> None:
    """A validly signed refresh token that was already rotated means it was copied. Revoke everything."""
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
    from rest_framework_simplejwt.tokens import UntypedToken

    try:
        token = UntypedToken(raw)
    except TokenError:
        return
    if token.get("token_type") != "refresh":
        return
    if not BlacklistedToken.objects.filter(token__jti=token.get("jti")).exists():
        return
    user = User.objects.filter(pk=token.get("sub")).first()
    if user is not None:
        services.revoke_all_tokens(user)
        record("auth.refresh_token_reuse_detected", target=user)


class PublicView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list[type] = []


class RegisterView(PublicView):
    throttle_scope = "auth_register"

    @extend_schema(request=RegisterSerializer, responses={202: MessageResponse})
    def post(self, request: Request) -> Response:
        data = RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        from django.core.exceptions import ValidationError as DjangoValidationError

        try:
            services.register_user(**data.validated_data)
        except DjangoValidationError as exc:
            raise _password_errors(exc) from exc
        return Response(
            {"detail": "Check your email to verify your address and finish signing up."},
            status=status.HTTP_202_ACCEPTED,
        )


class LoginView(PublicView):
    throttle_scope = "auth_login"

    @extend_schema(request=LoginSerializer, responses={200: TokenResponse})
    def post(self, request: Request) -> Response:
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = normalize_email(data.validated_data["email"])
        user = authenticate(request._request, email=email, password=data.validated_data["password"])
        if user is None:
            record("auth.login_failed", target=User.objects.filter(email=email).first())
            raise DomainError("invalid_credentials", "Email or password is incorrect.", status_code=401)
        record("auth.login", actor=user, target=user)
        return _token_response(user, issue_tokens(user))


class RefreshView(PublicView):
    throttle_scope = "auth_refresh"

    @extend_schema(request=None, responses={200: TokenResponse})
    def post(self, request: Request) -> Response:
        _require_csrf_header(request)
        raw = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if not raw:
            raise DomainError("not_authenticated", "Sign in again.", status_code=401)
        try:
            refresh = RefreshToken(raw)  # rejects expired, tampered, and blacklisted tokens
            user = User.objects.filter(pk=refresh["sub"], is_active=True).first()
            if user is None or refresh.get(TOKEN_VERSION_CLAIM) != user.token_version:
                raise TokenError("revoked")
            refresh.blacklist()  # rotation: this refresh token can never be used again
        except TokenError:
            _handle_refresh_reuse(raw)
            return _clear_cookie(
                Response(
                    {"error": {"code": "session_expired", "message": "Sign in again.", "details": None}},
                    status=401,
                )
            )
        return _token_response(user, issue_tokens(user))


class LogoutView(PublicView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        _require_csrf_header(request)
        raw = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if raw:
            try:
                token = RefreshToken(raw)
                token.blacklist()
                record("auth.logout", target=User.objects.filter(pk=token["sub"]).first())
            except TokenError:
                pass
        return _clear_cookie(Response(status=status.HTTP_204_NO_CONTENT))


class LogoutAllView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        services.revoke_all_tokens(request.user)
        record("auth.logout_all", actor=request.user, target=request.user)
        return _clear_cookie(Response(status=status.HTTP_204_NO_CONTENT))


class VerifyEmailView(PublicView):
    throttle_scope = "auth_email"

    @extend_schema(request=UidTokenSerializer, responses={200: UserSerializer})
    def post(self, request: Request) -> Response:
        data = UidTokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.verify_email(**data.validated_data)
        return Response(UserSerializer(user).data)


class ResendVerificationView(APIView):
    throttle_scope = "auth_email"

    @extend_schema(request=None, responses={202: MessageResponse})
    def post(self, request: Request) -> Response:
        services.send_verification_email(request.user)
        return Response({"detail": "If your email is not verified yet, a new link is on its way."}, status=202)


class PasswordResetRequestView(PublicView):
    throttle_scope = "auth_email"

    @extend_schema(request=EmailSerializer, responses={202: MessageResponse})
    def post(self, request: Request) -> Response:
        data = EmailSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.request_password_reset(email=data.validated_data["email"])
        return Response({"detail": "If an account exists for that email, a reset link is on its way."}, status=202)


class PasswordResetConfirmView(PublicView):
    throttle_scope = "auth_email"

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: MessageResponse})
    def post(self, request: Request) -> Response:
        from django.core.exceptions import ValidationError as DjangoValidationError

        data = PasswordResetConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            services.reset_password(**data.validated_data)
        except DjangoValidationError as exc:
            raise _password_errors(exc) from exc
        return _clear_cookie(Response({"detail": "Password updated. Sign in with your new password."}))


class MeView(APIView):
    @extend_schema(responses={200: UserSerializer})
    def get(self, request: Request) -> Response:
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=UserSerializer, responses={200: UserSerializer})
    def patch(self, request: Request) -> Response:
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ConsentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = ["id", "purpose", "notice_version", "granted_at", "withdrawn_at"]


class ConsentUpdateSerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=ConsentPurpose.choices)
    granted = serializers.BooleanField()


class ConsentView(APIView):
    @extend_schema(responses={200: ConsentSerializer(many=True)})
    def get(self, request: Request) -> Response:
        records = ConsentRecord.objects.filter(user=request.user).order_by("-granted_at")
        return Response(ConsentSerializer(records, many=True).data)

    @extend_schema(request=ConsentUpdateSerializer, responses={200: ConsentSerializer(many=True)})
    def post(self, request: Request) -> Response:
        data = ConsentUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.set_consent(request.user, **data.validated_data)
        return self.get(request)


class ExportSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserDataExportRequest
        fields = ["id", "status", "created_at", "completed_at", "error_code"]


class DataExportListView(APIView):
    @extend_schema(responses={200: ExportSerializer(many=True)})
    def get(self, request: Request) -> Response:
        exports = UserDataExportRequest.objects.filter(owner=request.user).order_by("-created_at")[:20]
        return Response(ExportSerializer(exports, many=True).data)

    @extend_schema(request=None, responses={202: ExportSerializer})
    def post(self, request: Request) -> Response:
        export = privacy.request_data_export(request.user)
        export.refresh_from_db()
        return Response(ExportSerializer(export).data, status=202)


class DataExportDownloadView(APIView):
    @extend_schema(responses={(200, "application/json"): bytes})
    def get(self, request: Request, export_id: str) -> FileResponse:
        export = UserDataExportRequest.objects.filter(owner=request.user, pk=export_id).first()
        if export is None or export.status != ExportStatus.COMPLETED:
            raise DomainError("not_found", "Export not found or not ready.", status_code=404)
        record("privacy.export_downloaded", actor=request.user, target=export)
        return FileResponse(
            default_storage.open(export.storage_key, "rb"),
            as_attachment=True,
            filename="careerpilot-export.json",
            content_type="application/json",
        )


class DeleteAccountView(APIView):
    @extend_schema(request=PasswordSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        data = PasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        privacy.delete_account(request.user, password=data.validated_data["password"])
        return _clear_cookie(Response(status=status.HTTP_204_NO_CONTENT))
