from django.db import migrations

ROLE = "user"
VIEW = ("can_view",)
# rights the role needs for the cards of My Work to work
GRANTS = {
    "my-work": VIEW, "new-material-request": VIEW, "all-materials": VIEW, "audit-trail": VIEW,
    "my-requests": VIEW,
    # Save Draft / Submit; with WORKFLOW_ENFORCED on, the material record changes only when the TL approves
    "item-master-2": ("can_view", "can_create", "can_edit"),
}


def forwards(apps, schema_editor):
    """Adds the My Work dashboard screens (existing permission rows are kept) and opens them, My Material Requests
    and Material Enrichment Update to the "user" role, if there is one."""
    Role = apps.get_model("core", "Role")
    Page = apps.get_model("core", "Page")
    RolePermission = apps.get_model("core", "RolePermission")
    from core.role_matrix import seed
    seed(Role, Page, RolePermission, reset=False)

    for role in Role.objects.filter(name__iexact=ROLE, is_admin=False):
        for route, flags in GRANTS.items():
            perm, _ = RolePermission.objects.get_or_create(role=role, page=Page.objects.get(route=route))
            for flag in flags:
                setattr(perm, flag, True)
            perm.save()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0026_rename_master_menus"),
    ]

    operations = [
        # not undone on rollback: an admin may have changed the same rows in Role Permissions since
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
