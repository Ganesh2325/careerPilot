from django.urls import path

from . import api

item = "<uuid:application_id>/"

urlpatterns = [
    path("", api.ApplicationListView.as_view(), name="application-list"),
    path("metrics/", api.MetricsView.as_view(), name="application-metrics"),
    path(item, api.ApplicationDetailView.as_view(), name="application-detail"),
    path(f"{item}prepare/", api.PrepareView.as_view(), name="application-prepare"),
    path(f"{item}answers/", api.AnswersView.as_view(), name="application-answers"),
    path(f"{item}questions/", api.QuestionsView.as_view(), name="application-questions"),
    path(f"{item}questions/<uuid:question_id>/", api.QuestionDetailView.as_view(), name="application-question"),
    path(f"{item}cover-letter/", api.CoverLetterView.as_view(), name="application-cover-letter"),
    path(f"{item}cover-letter/export/", api.CoverLetterExportView.as_view(), name="application-cover-letter-export"),
    path(f"{item}approve/", api.ApproveView.as_view(), name="application-approve"),
    path(f"{item}revoke-approval/", api.RevokeApprovalView.as_view(), name="application-revoke-approval"),
    path(f"{item}reject/", api.WithdrawView.as_view(), name="application-reject"),
    path(f"{item}withdraw/", api.WithdrawView.as_view(), name="application-withdraw"),
    path(f"{item}mark-submitted/", api.MarkSubmittedView.as_view(), name="application-mark-submitted"),
    path(f"{item}confirm-separate/", api.ConfirmSeparateView.as_view(), name="application-confirm-separate"),
    path(f"{item}relink/", api.RelinkView.as_view(), name="application-relink"),
    path(f"{item}status/", api.StatusView.as_view(), name="application-status"),
]
