from django.db import migrations


def forwards(apps, schema_editor):
    """Adds the PM Approvals screen (core/role_matrix.py WORKFLOW group); existing permission rows are kept.
    Project Managers reach it through their role (workflow/menu.py), not through these flags."""
    from core.role_matrix import seed
    seed(apps.get_model('core', 'Role'), apps.get_model('core', 'Page'), apps.get_model('core', 'RolePermission'),
         reset=False)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0031_user_team'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
