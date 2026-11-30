from django.db import migrations, models


def reserve_current_addresses(apps, schema_editor):
    alias = schema_editor.connection.alias
    Project = apps.get_model("projects", "Project")
    Address = apps.get_model("projects", "ProjectAddress")
    Address.objects.using(alias).bulk_create(
        (Address(slug=slug) for slug in Project.objects.using(alias).values_list("slug", flat=True)), batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("projects", "0012_project_max_players")]
    operations = [
        migrations.CreateModel(name="ProjectAddress", fields=[
            ("slug", models.CharField(max_length=30, primary_key=True, serialize=False))]),
        migrations.RunPython(reserve_current_addresses, migrations.RunPython.noop),
    ]
