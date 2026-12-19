from django.db import migrations


def forwards(apps, schema_editor):
    Profile = apps.get_model("buyerrehearsal", "Profile")
    # The previous interface was Russian. Keep it for existing accounts instead
    # of silently switching people to English after the upgrade.
    Profile.objects.filter(language="en", guest=True).update(language="ru")
    Profile.objects.filter(language="en").exclude(guest=True).update(language="ru")


def backwards(apps, schema_editor):
    Profile = apps.get_model("buyerrehearsal", "Profile")
    Profile.objects.update(language="en")


class Migration(migrations.Migration):
    dependencies = [("buyerrehearsal", "0002_meeting_assignment_key_meeting_outcome_notice_kind_and_more")]
    operations = [migrations.RunPython(forwards, backwards)]