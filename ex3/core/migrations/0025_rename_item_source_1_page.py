from django.db import migrations

# Display-name change only (Page.name = the menu label). Pages are matched by route everywhere
# (menu, guards, permissions), so the route and its permission rows stay as they are.
ROUTE, OLD_NAME, NEW_NAME = "item-source-1", "Item Source 1", "Client Source Data"


def forwards(apps, schema_editor):
    apps.get_model("core", "Page").objects.filter(route=ROUTE).update(name=NEW_NAME)


def backwards(apps, schema_editor):
    apps.get_model("core", "Page").objects.filter(route=ROUTE).update(name=OLD_NAME)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0024_seed_classification_master_1_page"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
