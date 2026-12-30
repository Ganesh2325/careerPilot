from django.urls import path

from . import api, generation_api

urlpatterns = [
    path("", api.ResumeListView.as_view(), name="resumes"),
    path("upload/", api.ResumeUploadView.as_view(), name="resume-upload"),
    path("document/", generation_api.MasterDocumentView.as_view(), name="resume-document"),
    path("document/export/", generation_api.MasterDocumentExportView.as_view(), name="resume-document-export"),
    path("tailor/", generation_api.TailorView.as_view(), name="resume-tailor"),
    path("generations/", generation_api.GenerationListView.as_view(), name="resume-generations"),
    path(
        "generations/<uuid:generation_id>/",
        generation_api.GenerationDetailView.as_view(),
        name="resume-generation-detail",
    ),
    path(
        "generations/<uuid:generation_id>/changes/<uuid:change_id>/revert/",
        generation_api.ChangeRevertView.as_view(),
        name="resume-generation-change-revert",
    ),
    path(
        "generations/<uuid:generation_id>/changes/<uuid:change_id>/restore/",
        generation_api.ChangeRestoreView.as_view(),
        name="resume-generation-change-restore",
    ),
    path(
        "generations/<uuid:generation_id>/accept/",
        generation_api.GenerationAcceptView.as_view(),
        name="resume-generation-accept",
    ),
    path(
        "generations/<uuid:generation_id>/export/",
        generation_api.GenerationExportView.as_view(),
        name="resume-generation-export",
    ),
    path("<uuid:resume_id>/", api.ResumeDetailView.as_view(), name="resume-detail"),
    path("versions/<uuid:version_id>/", api.ResumeVersionDetailView.as_view(), name="resume-version-detail"),
    path("versions/<uuid:version_id>/extract/", api.ResumeVersionExtractView.as_view(), name="resume-version-extract"),
    path("versions/<uuid:version_id>/file/", api.ResumeVersionFileView.as_view(), name="resume-version-file"),
]
