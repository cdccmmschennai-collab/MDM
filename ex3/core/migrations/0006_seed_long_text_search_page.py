from django.db import migrations


def forwards(apps, schema_editor):
    # Idempotent: adds the "long-text-search" page and its permission rows (SEARCH group
    # flags per role); existing permission rows are left untouched.
    from core.role_matrix import seed
    seed(
        apps.get_model("core", "Role"),
        apps.get_model("core", "Page"),
        apps.get_model("core", "RolePermission"),
        reset=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0005_seed_login_history_page"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
