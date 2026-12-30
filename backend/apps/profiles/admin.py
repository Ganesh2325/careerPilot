from django.contrib import admin

from .models import CandidateProfile


@admin.register(CandidateProfile)
class CandidateProfileAdmin(admin.ModelAdmin):
    list_display = ["owner", "experience_level", "onboarding_step", "onboarding_completed_at"]
    # Facts and resume text are deliberately not exposed in the admin.
