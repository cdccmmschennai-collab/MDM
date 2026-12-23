from django.db import migrations

# team code -> Discipline Master code (library.DisciplineMaster.discipline)
TEAM_DISCIPLINES = {'MECH': 'MECH', 'ELEC': 'ELECT', 'INST': 'INST'}


def forwards(apps, schema_editor):
    """Each team's TL works on one discipline. A discipline missing from this database is skipped
    (the Admin can set it later in Django admin, Teams)."""
    Team = apps.get_model('workflow', 'Team')
    DisciplineMaster = apps.get_model('library', 'DisciplineMaster')
    for code, discipline in TEAM_DISCIPLINES.items():
        d = DisciplineMaster.objects.filter(discipline=discipline).first()
        if d is not None:
            Team.objects.filter(code=code, discipline__isnull=True).update(discipline=d)


class Migration(migrations.Migration):

    dependencies = [
        ('workflow', '0006_class_assignment_and_team_discipline'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
