from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gamedata", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="storeentry",
            name="size",
            field=models.PositiveIntegerField(db_default=0, default=0),
        ),
        # Existing saves count toward the new limits at the size of their stored JSON.
        migrations.RunSQL(
            "UPDATE gamedata_storeentry SET size = octet_length(value::text)",
            migrations.RunSQL.noop,
        ),
    ]
