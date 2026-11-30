from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("serving", "0002_buildreview_browser_checked_and_more")]
    operations = [
        migrations.AddField(model_name="buildreview", name="browser_policy",
                            field=models.CharField(max_length=64, blank=True, db_default="")),
        migrations.AddField(model_name="scanmonth", name="browser_seconds",
                            field=models.PositiveIntegerField(default=0, db_default=0))
    ]
