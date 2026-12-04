from django.db import migrations

# Display-name change only (Page.name = the menu label). Pages are matched by route everywhere
# (menu, guards, permissions), so routes and their permission rows stay as they are.
NEW_NAMES = {
    "item-master": ("Item Master", "Material Enrichment"),
    "item-master-2": ("Item Master 2", "Material Enrichment Update"),
}

# The Item Master 1 screen is removed; its RolePermission rows go with it (FK on_delete=CASCADE).
REMOVED = ("item-master-1", "Item Master 1")


def forwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    Page.objects.filter(route=REMOVED[0]).delete()
    for route, (_old, new) in NEW_NAMES.items():
        Page.objects.filter(route=route).update(name=new)


def backwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for route, (old, _new) in NEW_NAMES.items():
        Page.objects.filter(route=route).update(name=old)
    # The page row comes back; its old permission rows cannot (run `manage.py seed_roles` to re-add defaults).
    route, name = REMOVED
    if not Page.objects.filter(route=route).exists():
        Page.objects.create(route=route, name=name)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0010_seed_item_master_2_page"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
