from django.urls import path

from . import api

auth_urlpatterns = [
    path("register/", api.RegisterView.as_view(), name="auth-register"),
    path("login/", api.LoginView.as_view(), name="auth-login"),
    path("refresh/", api.RefreshView.as_view(), name="auth-refresh"),
    path("logout/", api.LogoutView.as_view(), name="auth-logout"),
    path("logout-all/", api.LogoutAllView.as_view(), name="auth-logout-all"),
    path("verify-email/", api.VerifyEmailView.as_view(), name="auth-verify-email"),
    path("verify-email/resend/", api.ResendVerificationView.as_view(), name="auth-verify-email-resend"),
    path("password-reset/", api.PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path("password-reset/confirm/", api.PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),
    path("me/", api.MeView.as_view(), name="auth-me"),
]

account_urlpatterns = [
    path("consents/", api.ConsentView.as_view(), name="account-consents"),
    path("exports/", api.DataExportListView.as_view(), name="account-exports"),
    path("exports/<uuid:export_id>/download/", api.DataExportDownloadView.as_view(), name="account-export-download"),
    path("delete/", api.DeleteAccountView.as_view(), name="account-delete"),
]
