import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gitstore", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="gitobject",
            name="created_at",
            # Objects that already exist count as created now, so the first collection leaves them alone.
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
    ]
