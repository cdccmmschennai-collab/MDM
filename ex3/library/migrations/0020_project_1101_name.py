from django.db import migrations

OLD, NEW = 'MM Auto Generate', 'Material code Generate'


def rename(before, after):
    def run(apps, schema_editor):
        # only Project 1101, and only while it still has the expected name
        apps.get_model('library', 'ProjectConfiguration').objects.filter(
            project_code='1101', client_name=before).update(client_name=after)
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0019_project_1101_my_work'),
    ]

    operations = [
        migrations.RunPython(rename(OLD, NEW), rename(NEW, OLD)),
    ]
