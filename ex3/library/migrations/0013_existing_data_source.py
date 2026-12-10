from django.db import migrations

NAME = 'Existing Data'


def forwards(apps, schema_editor):
    """Add the "Existing Data" Data Source (Material Enrichment Update: source of values the item already had)."""
    DataSourceMaster = apps.get_model('library', 'DataSourceMaster')
    if not DataSourceMaster.objects.filter(dataSource_value__iexact=NAME).exists():
        DataSourceMaster.objects.create(dataSource_value=NAME)


def backwards(apps, schema_editor):
    # Only remove it while nothing uses it: ItemMasterAttribute.datasource is on_delete=CASCADE, so deleting a
    # source in use would delete those attribute rows too.
    DataSourceMaster = apps.get_model('library', 'DataSourceMaster')
    ItemMasterAttribute = apps.get_model('library', 'ItemMasterAttribute')
    for source in DataSourceMaster.objects.filter(dataSource_value__iexact=NAME):
        if not ItemMasterAttribute.objects.filter(datasource=source).exists():
            source.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0012_item_master_attachment_item_code'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
