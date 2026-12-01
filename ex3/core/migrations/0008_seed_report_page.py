from django.db import migrations


def forwards(apps, schema_editor):
    # Idempotent: adds the "report" page and its permission rows (SEARCH group flags per
    # role: view + export); existing permission rows are left untouched.
    from core.role_matrix import seed
    seed(
        apps.get_model("core", "Role"),
        apps.get_model("core", "Page"),
        apps.get_model("core", "RolePermission"),
        reset=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_seed_item_master_1_page"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
