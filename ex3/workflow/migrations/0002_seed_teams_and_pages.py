from django.db import migrations

TEAMS = [('MECH', 'Mechanical Team'), ('ELEC', 'Electrical Team'), ('INST', 'Instrumentation Team')]


def forwards(apps, schema_editor):
    """Idempotent.
    - The three teams, without TL or members: the Admin assigns them in Team Management.
    - The workflow screens (core/role_matrix.py WORKFLOW group) and their permission rows, the same way the core
      seed migrations add screens (0008_seed_report_page): existing permission rows are left untouched.
      Only Admin gets the flags; the other roles reach the screens through their team (workflow/menu.py)."""
    Team = apps.get_model('workflow', 'Team')
    for code, name in TEAMS:
        Team.objects.get_or_create(code=code, defaults={'name': name})

    from core.role_matrix import seed
    seed(apps.get_model('core', 'Role'), apps.get_model('core', 'Page'), apps.get_model('core', 'RolePermission'),
         reset=False)


class Migration(migrations.Migration):

    dependencies = [
        ('workflow', '0001_initial'),
        ('core', '0026_rename_master_menus'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
