from django.urls import path

from . import api

urlpatterns = [
    path("", api.JobListView.as_view(), name="jobs"),
    path("manual/", api.ManualJobView.as_view(), name="jobs-manual"),
    path("import-url/", api.ImportUrlView.as_view(), name="jobs-import-url"),
    path("sources/", api.SourceListView.as_view(), name="jobs-sources"),
    path("board-subscriptions/", api.BoardSubscriptionListView.as_view(), name="jobs-board-subscriptions"),
    path(
        "board-subscriptions/<uuid:subscription_id>/",
        api.BoardSubscriptionDetailView.as_view(),
        name="jobs-board-subscription-detail",
    ),
    path("search/", api.SearchView.as_view(), name="jobs-search"),
    path("search-runs/", api.SearchRunListView.as_view(), name="jobs-search-runs"),
    path("search-runs/<uuid:run_id>/", api.SearchRunDetailView.as_view(), name="jobs-search-run-detail"),
    path("<uuid:job_id>/", api.JobDetailView.as_view(), name="job-detail"),
    path("<uuid:job_id>/match/", api.JobMatchView.as_view(), name="job-match"),
    path("<uuid:job_id>/save/", api.JobSaveView.as_view(), name="job-save"),
    path("<uuid:job_id>/unsave/", api.JobUnsaveView.as_view(), name="job-unsave"),
    path("<uuid:job_id>/reject/", api.JobRejectView.as_view(), name="job-reject"),
    path("<uuid:job_id>/restore/", api.JobRestoreView.as_view(), name="job-restore"),
    path("<uuid:job_id>/verify/", api.JobVerifyView.as_view(), name="job-verify"),
    path("<uuid:job_id>/duplicates/resolve/", api.JobResolveDuplicateView.as_view(), name="job-duplicates-resolve"),
]
