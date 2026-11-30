from django.db import migrations, models
from django.db.models import F


def restore_recovery_addresses(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    users = User.objects.using(schema_editor.connection.alias)
    changed = users.exclude(verified_email="").exclude(email="").exclude(email__iexact=F("verified_email"))
    for user in changed.order_by("pk").iterator():
        # A previously released address may already belong to another account.
        others = users.exclude(pk=user.pk)
        available = not (others.filter(email__iexact=user.verified_email).exists() or
                         others.filter(verified_email__iexact=user.verified_email).exists())
        users.filter(pk=user.pk).update(email=user.verified_email if available else "", pending_email=user.email)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_user_session_generation")]
    operations = [
        migrations.AddField(model_name="user", name="pending_email", field=models.EmailField(blank=True, db_default="", max_length=254)),
        migrations.RunPython(restore_recovery_addresses, migrations.RunPython.noop),
    ]
