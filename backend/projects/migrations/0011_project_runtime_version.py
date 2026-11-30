from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("projects", "0010_project_service_purpose_project_suspended_and_more")]

    operations = [
        migrations.AddField(
            model_name="project",
            name="runtime_version",
            field=models.CharField(default="1", db_default="1", max_length=20, editable=False),
        ),
    ]
