from django.db import migrations


def forwards(apps, schema_editor):
    from core.role_matrix import seed
    seed(
        apps.get_model("core", "Role"),
        apps.get_model("core", "Page"),
        apps.get_model("core", "RolePermission"),
        reset=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_role_is_admin"),
    ]

    operations = [
        # Reverse is a no-op: seeded roles/pages are left in place.
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
