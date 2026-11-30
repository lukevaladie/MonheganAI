from django.db import migrations, models
import django.db.models.deletion


def inventory(apps, schema_editor):
    Review = apps.get_model("serving", "BuildReview")
    Asset = apps.get_model("projects", "Asset")
    Sealed = apps.get_model("serving", "SealedAsset")
    for game, assets in Review.objects.exclude(assets={}).values_list("project_id", "assets").iterator():
        rows = Asset.objects.filter(project_id=game, public_id__in=assets).values_list("pk", "public_id")
        Sealed.objects.bulk_create([Sealed(asset_id=pk, digest=assets[public]) for pk, public in rows], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [("serving", "0003_browser_budget")]
    operations = [
        migrations.CreateModel(name="SealedAsset", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("digest", models.CharField(max_length=64)),
            ("asset", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="projects.asset")),
        ], options={"constraints": [models.UniqueConstraint(fields=("asset", "digest"), name="one_sealed_asset_copy")]}),
        migrations.RunPython(inventory, migrations.RunPython.noop),
    ]
