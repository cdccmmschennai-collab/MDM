from django.db import migrations

# Display name only (Page.name = the menu / Role Permissions label). Pages are matched by route everywhere
# (menu, guards, permissions), so the "audit-trail" route and its permission rows stay as they are.
ROUTE = "audit-trail"
BEFORE, AFTER = "Audit Trail", "Returned Items"


def forwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    # only the default name: a page an admin renamed in the database keeps its name; Page.name is unique
    if not Page.objects.filter(name=AFTER).exclude(route=ROUTE).exists():
        Page.objects.filter(route=ROUTE, name=BEFORE).update(name=AFTER)


def backwards(apps, schema_editor):
    Page = apps.get_model("core", "Page")
    if not Page.objects.filter(name=BEFORE).exclude(route=ROUTE).exists():
        Page.objects.filter(route=ROUTE, name=AFTER).update(name=BEFORE)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0029_user_employee_information"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
