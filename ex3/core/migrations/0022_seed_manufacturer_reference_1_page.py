from django.db import migrations

ROUTE, NAME, SOURCE_ROUTE = "manufacturer-reference-1", "Manufacturer Reference 1", "manufacturer-reference"
FLAGS = ("can_view", "can_create", "can_edit", "can_delete", "can_export")


def forwards(apps, schema_editor):
    """Adds the Master 1 > Manufacturer Reference 1 page; each role starts with the access it has on Manufacturer Reference."""
    Page = apps.get_model("core", "Page")
    RolePermission = apps.get_model("core", "RolePermission")
    page = Page.objects.filter(route=ROUTE).first() or Page.objects.create(route=ROUTE, name=NAME)
    for perm in RolePermission.objects.filter(page__route=SOURCE_ROUTE):
        RolePermission.objects.get_or_create(
            role=perm.role, page=page, defaults={f: getattr(perm, f) for f in FLAGS})


def backwards(apps, schema_editor):
    # permission rows go with the page (FK on_delete=CASCADE)
    apps.get_model("core", "Page").objects.filter(route=ROUTE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0021_seed_manufacturer_details_1_page"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
