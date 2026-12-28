from django.db import migrations

PROJECT = {
    'project_code': '1100',
    'client_name': 'Abu Dhabi National Oil Company',
    'no_of_user': '13',
    'coding_logic': 'Existing',
}


def forwards(apps, schema_editor):
    """
    Project 1100, the code users enter after login. The application keeps a single configuration record, so the
    existing one is updated in place. Only these four fields change: nm_code_length in particular is still needed
    to number the first template (TemplateMaster.generate_template_id).
    """
    ProjectConfiguration = apps.get_model('library', 'ProjectConfiguration')
    # same record the Project Configuration page shows: the latest one
    config = (ProjectConfiguration.objects.filter(project_code=PROJECT['project_code']).first()
              or ProjectConfiguration.objects.order_by('-created_date').first()
              or ProjectConfiguration(nm_code_length=0, seq_code_prefix=0, type_of_logic='', short_desc_delimiter=''))
    for field, value in PROJECT.items():
        setattr(config, field, value)
    config.save()


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0014_material_edit_lock'),
    ]

    operations = [
        # the previous details are not kept, so going back leaves the record as it is
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
