from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("search-profiles", api.CareerSearchProfileViewSet, basename="search-profile")
router.register("companies", api.CompanyPreferenceViewSet, basename="company-preference")

urlpatterns = [
    path("automation-permissions/", api.AutomationPermissionView.as_view(), name="automation-permissions"),
    path("automation-permissions/disable-all/", api.DisableAutomationView.as_view(), name="automation-disable-all"),
    *router.urls,
]
