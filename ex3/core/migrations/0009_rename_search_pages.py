from django.db import migrations

# Display-name change only: the sidebar label (Page.name). Pages are matched by route
# everywhere (menu, guards, permissions), so routes and permission rows are untouched.
NEW_NAMES = {
    "advanced-search": ("Advanced Search", "Search (MFR & Long Text)"),
    "item-search": ("Item Master Search", "Classification Value Search"),
}


def forwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for route, (_old, new) in NEW_NAMES.items():
        Page.objects.filter(route=route).update(name=new)


def backwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for route, (old, _new) in NEW_NAMES.items():
        Page.objects.filter(route=route).update(name=old)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_seed_report_page"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
