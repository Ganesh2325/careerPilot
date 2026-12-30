from django.urls import path

from . import api

urlpatterns = [
    path("", api.ProfileView.as_view(), name="profile"),
    path("onboarding/", api.OnboardingView.as_view(), name="profile-onboarding"),
    path("facts/", api.FactListView.as_view(), name="profile-facts"),
    path("facts/review/", api.FactReviewView.as_view(), name="profile-facts-review"),
    path("facts/<uuid:fact_id>/", api.FactDetailView.as_view(), name="profile-fact-detail"),
    path("versions/", api.ProfileVersionListView.as_view(), name="profile-versions"),
]
