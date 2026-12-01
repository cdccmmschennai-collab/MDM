from django.db import migrations


def forwards(apps, schema_editor):
    # Idempotent: adds the "login-history" page and its permission rows (Admin full,
    # other roles none); existing permission rows are left untouched.
    from core.role_matrix import seed
    seed(
        apps.get_model("core", "Role"),
        apps.get_model("core", "Page"),
        apps.get_model("core", "RolePermission"),
        reset=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_loginhistory"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
