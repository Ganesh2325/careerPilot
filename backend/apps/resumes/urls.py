from django.urls import path

from . import api

urlpatterns = [
    path("", api.ResumeListView.as_view(), name="resumes"),
    path("upload/", api.ResumeUploadView.as_view(), name="resume-upload"),
    path("<uuid:resume_id>/", api.ResumeDetailView.as_view(), name="resume-detail"),
    path("versions/<uuid:version_id>/", api.ResumeVersionDetailView.as_view(), name="resume-version-detail"),
    path("versions/<uuid:version_id>/extract/", api.ResumeVersionExtractView.as_view(), name="resume-version-extract"),
    path("versions/<uuid:version_id>/file/", api.ResumeVersionFileView.as_view(), name="resume-version-file"),
]
