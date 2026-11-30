from django.db import migrations


def unlist_seeded_demos(apps, schema_editor):
    project = apps.get_model("projects", "Project")
    project.objects.using(schema_editor.connection.alias).filter(
        created_by__username="demo", slug__in=("pond", "puffin-dash"), listed=True
    ).update(listed=False)


class Migration(migrations.Migration):
    dependencies = [("projects", "0006_project_about")]

    # A rollback should respect subsequent listing decisions by the owner.
    operations = [migrations.RunPython(unlist_seeded_demos, migrations.RunPython.noop)]
