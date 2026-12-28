from django.db import migrations


def forwards(apps, schema_editor):
    """Adds the User History screen (core/role_matrix.py WORKFLOW group); existing permission rows are kept.
    Team Leaders and Project Managers reach it through their team / role (workflow/menu.py)."""
    from core.role_matrix import seed
    seed(apps.get_model('core', 'Role'), apps.get_model('core', 'Page'), apps.get_model('core', 'RolePermission'),
         reset=False)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0034_loginhistory_last_seen_at'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
