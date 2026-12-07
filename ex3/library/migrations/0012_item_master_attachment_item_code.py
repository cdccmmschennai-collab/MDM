"""
Attachments (Material Enrichment Update, Attachment tab) are linked to the Material Code, so files can be
added before the enriched item is saved. Existing rows get the Material Code of their enriched item.
"""
import django.db.models.deletion
from django.db import migrations, models


def fill_item_code(apps, schema_editor):
    Attachment = apps.get_model('library', 'ItemMasterAttachments')
    for row in Attachment.objects.filter(item_code__isnull=True, ItemMaster__isnull=False).select_related('ItemMaster'):
        row.item_code_id = row.ItemMaster.item_code_id
        row.save(update_fields=['item_code'])


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0011_manufacturer_website'),
    ]

    operations = [
        migrations.AddField(
            model_name='itemmasterattachments',
            name='item_code',
            field=models.ForeignKey(blank=True, db_column='item_code', null=True,
                                    on_delete=django.db.models.deletion.CASCADE,
                                    related_name='material_code_attachments',
                                    to='library.itemsource', to_field='material_code'),
        ),
        migrations.AlterField(
            model_name='itemmasterattachments',
            name='ItemMaster',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='attachments', to='library.itemmaster'),
        ),
        migrations.RunPython(fill_item_code, migrations.RunPython.noop),
    ]
