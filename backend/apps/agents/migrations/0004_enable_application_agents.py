"""Turn the new application agents on for users who already saved agent settings."""

from django.db import migrations

NEW_AGENTS = ("application_preparation", "cover_letter", "application_quality", "application_tracking")


def enable(apps, schema_editor):
    settings_model = apps.get_model("agents", "AgentSettings")
    for row in settings_model.objects.all():
        enabled = list(row.enabled_agents or [])
        row.enabled_agents = enabled + [name for name in NEW_AGENTS if name not in enabled]
        row.save(update_fields=["enabled_agents"])


class Migration(migrations.Migration):
    dependencies = [("agents", "0003_max_applications_per_workflow")]

    operations = [migrations.RunPython(enable, migrations.RunPython.noop)]
