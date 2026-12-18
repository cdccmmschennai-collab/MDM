from django.db import migrations

# Display names only (Page.name = the menu / header-tab / Role Permissions label). Pages are matched by route
# everywhere (menu, guards, permissions), so routes and permission rows stay as they are.
#   - the old "Master" screens become "<name> (Old)" (their menu, "Master Old", is hidden in the app);
#   - the "Master 1" screens (now the "Master" menu) lose the " 1": "UOM Master 1" -> "UOM Master".
# Page.name is unique, so the old screens are renamed first, freeing their names.
OLD_SUFFIX = " (Old)"
OLD_MASTER_ROUTES = [
    "uoms", "attributes", "manufacturer-details", "discipline", "value-master", "manufacturer-reference",
    "noun-master", "modifier-master", "classification-value", "classification-master", "material-group",
    "item-source", "data-source",
]
# route -> (name before, name after); item-source-1 is already "Client Source Data"
MASTER_1_PAGES = {
    "uom-master-1": ("UOM Master 1", "UOM Master"),
    "attribute-master-1": ("Attribute Master 1", "Attribute Master"),
    "discipline-1": ("Discipline 1", "Discipline"),
    "value-master-1": ("Value Master 1", "Value Master"),
    "noun-master-1": ("Noun Master 1", "Noun Master"),
    "modifier-master-1": ("Modifier Master 1", "Modifier Master"),
    "material-group-1": ("Material Group 1", "Material Group"),
    "data-source-1": ("Data Source 1", "Data Source"),
    "manufacturer-details-1": ("Manufacturer Details 1", "Manufacturer Details"),
    "manufacturer-reference-1": ("Manufacturer Reference 1", "Manufacturer Reference"),
    "classification-value-1": ("Classification Value 1", "Classification Value"),
    "classification-master-1": ("Classification Master 1", "Classification Master"),
}


def forwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for page in Page.objects.filter(route__in=OLD_MASTER_ROUTES):
        if not page.name.endswith(OLD_SUFFIX):
            page.name = page.name + OLD_SUFFIX
            page.save(update_fields=["name"])
    for route, (before, after) in MASTER_1_PAGES.items():
        # only the default name: a page an admin renamed in the database keeps its name
        if not Page.objects.filter(name=after).exclude(route=route).exists():
            Page.objects.filter(route=route, name=before).update(name=after)


def backwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    for route, (before, after) in MASTER_1_PAGES.items():
        Page.objects.filter(route=route, name=after).update(name=before)
    for page in Page.objects.filter(route__in=OLD_MASTER_ROUTES):
        if page.name.endswith(OLD_SUFFIX):
            page.name = page.name[:-len(OLD_SUFFIX)]
            page.save(update_fields=["name"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0025_rename_item_source_1_page"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
