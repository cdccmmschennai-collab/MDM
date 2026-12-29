from django.db import migrations, models


def fill_submitted_by(apps, schema_editor):
    """Who submitted was not recorded before: the user who entered the material."""
    apps.get_model('library', 'ProjectMaterial').objects.filter(
        material_code__isnull=False).update(submitted_by=models.F('created_by'))


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0018_project_1101_drafts'),
    ]

    operations = [
        migrations.AddField(
            model_name='projectmaterial',
            name='submitted_by',
            field=models.IntegerField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='projectmaterial',
            name='deleted_date',
            field=models.DateTimeField(editable=False, null=True),
        ),
        migrations.RunPython(fill_submitted_by, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='projectmaterial',
            constraint=models.CheckConstraint(
                check=models.Q(deleted_date__isnull=True) | models.Q(material_code__isnull=True),
                name='chk_project_material_deleted'),
        ),
    ]
