from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.accounts.urls import account_urlpatterns, auth_urlpatterns
from apps.audit.api import MyAuditLogView
from apps.core.views import LiveView, ReadyView
from apps.dashboard.api import DashboardSummaryView

api_v1 = [
    path("auth/", include(auth_urlpatterns)),
    path("account/", include(account_urlpatterns)),
    path("account/audit-log/", MyAuditLogView.as_view(), name="account-audit-log"),
    path("profile/", include("apps.profiles.urls")),
    path("profile/", include("apps.preferences.urls")),
    path("resumes/", include("apps.resumes.urls")),
    path("jobs/", include("apps.jobs.urls")),
    path("agent/", include("apps.agents.urls")),
    path("applications/", include("apps.applications.urls")),
    path("dashboard/summary/", DashboardSummaryView.as_view(), name="dashboard-summary"),
    path("health/live/", LiveView.as_view(), name="health-live"),
    path("health/ready/", ReadyView.as_view(), name="health-ready"),
    path("schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
]

urlpatterns = [
    path("api/v1/", include(api_v1)),
    path(settings.ADMIN_URL if hasattr(settings, "ADMIN_URL") else "admin/", admin.site.urls),
]
