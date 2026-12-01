from django.db import migrations


def forwards(apps, schema_editor):
    # Idempotent: adds the "item-master-1" page and its permission rows (CATALOGUE group
    # flags per role, same as Item Master); existing permission rows are left untouched.
    from core.role_matrix import seed
    seed(
        apps.get_model("core", "Role"),
        apps.get_model("core", "Page"),
        apps.get_model("core", "RolePermission"),
        reset=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0006_seed_long_text_search_page"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
