"""Editing lock per material code (Material Enrichment Update). Adds one small table; no existing data is touched."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('library', '0013_existing_data_source'),
    ]

    operations = [
        migrations.CreateModel(
            name='MaterialEditLock',
            fields=[
                ('item_code', models.CharField(max_length=18, primary_key=True, serialize=False)),
                ('token', models.CharField(max_length=64)),
                ('started_at', models.DateTimeField()),
                ('expires_at', models.DateTimeField()),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+',
                                           to=settings.AUTH_USER_MODEL)),
            ],
            options={'db_table': 'mdm_material_edit_lock'},
        ),
    ]
