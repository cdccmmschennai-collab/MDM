from django.db import migrations

# Display names only (Page.name = the menu / header-tab / Role Permissions label). Pages are matched by route everywhere
# (menu, guards, permissions), so routes, permission rows and materials stay as they are.
#   - "Material Enrichment" (item-master) becomes "Material Enrichment Old"; the app hides it (services/hidden-routes.ts);
#   - "Material Enrichment Update" (item-master-2) becomes "Material Enrichment", the only one users see.
# Page.name is unique, so the old page is renamed first, freeing its name. Project 1101 has its own names
# (core/project_rules.py) and is not affected.
RENAMES = [
    # (route, name before, name after)
    ("item-master", "Material Enrichment", "Material Enrichment Old"),
    ("item-master-2", "Material Enrichment Update", "Material Enrichment"),
]


def rename(Page, route, before, after):
    # only the default name: a page an admin renamed in the database keeps its name
    if not Page.objects.filter(name=after).exclude(route=route).exists():
        Page.objects.filter(route=route, name=before).update(name=after)


def forwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for route, before, after in RENAMES:
        rename(Page, route, before, after)


def backwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for route, before, after in reversed(RENAMES):
        rename(Page, route, after, before)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0036_loginhistory_project_code"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
