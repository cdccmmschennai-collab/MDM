from django.db import migrations

OLD_NAME = 'Distributor Website'
NEW_NAME = 'Third Party Website'


def _rename(apps, old, new):
    DataSourceMaster = apps.get_model('library', 'DataSourceMaster')
    # Rename in place (same id), so attribute rows that already use it keep their reference.
    if not DataSourceMaster.objects.filter(dataSource_value__iexact=new).exists():
        DataSourceMaster.objects.filter(dataSource_value__iexact=old).update(dataSource_value=new)


def forwards(apps, schema_editor):
    _rename(apps, OLD_NAME, NEW_NAME)


def backwards(apps, schema_editor):
    _rename(apps, NEW_NAME, OLD_NAME)


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0007_mpn_verification'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
