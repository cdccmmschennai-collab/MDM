from django.db import migrations

PROJECT = {
    'project_code': '1101',
    'client_name': 'MM Auto Generate',
    'no_of_user': '1',
    'coding_logic': 'Auto',
}
# required by the Project Configuration page for Coding Logic "Auto": Material Code of 12 digits, serial of 4
AUTO_DETAILS = {'type_of_logic': 'NM Based', 'short_desc_delimiter': ',', 'nm_code_length': 12, 'seq_code_prefix': 4}


def forwards(apps, schema_editor):
    """
    Project 1101 as a second Project Configuration (Project 1100 is not touched), and the codes its Material Codes
    are built from: Class Codes 1000, 1001, ... by class name, Discipline Codes 01, 02, ... in the order they exist.
    """
    ProjectConfiguration = apps.get_model('library', 'ProjectConfiguration')
    ProjectConfiguration.objects.update_or_create(
        project_code=PROJECT['project_code'], defaults=PROJECT, create_defaults={**PROJECT, **AUTO_DETAILS})

    from library.services.project_codes import assign_class_codes, assign_discipline_codes
    assign_class_codes(apps.get_model('library', 'ClassMaster'))
    assign_discipline_codes(apps.get_model('library', 'DisciplineMaster'))


class Migration(migrations.Migration):

    dependencies = [
        ('library', '0016_project_1101_materials'),
    ]

    operations = [
        # nothing to undo: the columns go with 0016, and materials may already use the configuration
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
