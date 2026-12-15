"""
Default roles, screens (pages) and the permission matrix.

Used by migration 0003_seed_roles_pages and the `seed_roles` management command.
Flags: V=view, C=create, E=edit, D=delete, X=export.
Admins can change every flag afterwards in the Role Permissions screen.
"""

# (route, display name) - route must equal the Angular route AND the API prefix
PAGES = [
    ("uoms", "UOM Master"),
    ("attributes", "Attribute Master"),
    ("attributevalues", "Attribute Values Units"),
    ("manufacturer-details", "Manufacturer Details"),
    ("manufacturer-profile", "Manufacturer Profile"),
    ("discipline", "Discipline"),
    ("item-category", "Item Category"),
    ("value-master", "Value Master"),
    ("manufacturer-reference", "Manufacturer Reference"),
    ("noun-master", "Noun Master"),
    ("modifier-master", "Modifier Master"),
    ("project-configuration", "Project Configuration"),
    ("template-master", "Template Master"),
    ("classification-value", "Classification Value"),
    ("classification-master", "Classification Master"),
    ("material-group", "Material Group"),
    ("item-source", "Item Source"),
    ("item-master", "Material Enrichment"),
    ("item-master-2", "Material Enrichment Update"),
    ("data-source", "Data Source"),
    ("uom-master-1", "UOM Master 1"),
    ("attribute-master-1", "Attribute Master 1"),
    ("discipline-1", "Discipline 1"),
    ("value-master-1", "Value Master 1"),
    ("noun-master-1", "Noun Master 1"),
    ("modifier-master-1", "Modifier Master 1"),
    ("material-group-1", "Material Group 1"),
    ("item-source-1", "Client Source Data"),
    ("data-source-1", "Data Source 1"),
    ("manufacturer-details-1", "Manufacturer Details 1"),
    ("manufacturer-reference-1", "Manufacturer Reference 1"),
    ("classification-value-1", "Classification Value 1"),
    ("classification-master-1", "Classification Master 1"),
    ("advanced-search", "Search (MFR & Long Text)"),
    ("item-search", "Classification Value Search"),
    ("long-text-search", "Long Text Search"),
    ("report", "Report"),
    ("user-management", "User Management"),
    ("role-permissions", "Role Permissions"),
    ("login-history", "Login History"),
]

SETUP = ["project-configuration", "data-source", "data-source-1", "template-master"]
REFERENCE = [
    "uoms", "attributes", "attributevalues", "discipline", "item-category",
    "value-master", "noun-master", "modifier-master", "material-group",
    "manufacturer-details", "manufacturer-details-1", "manufacturer-profile", "uom-master-1", "attribute-master-1", "discipline-1", "value-master-1", "noun-master-1", "modifier-master-1", "material-group-1",
]
CATALOGUE = [
    "item-master", "item-master-2", "item-source", "item-source-1", "classification-master", "classification-master-1",
    "classification-value", "classification-value-1", "manufacturer-reference", "manufacturer-reference-1",
]
SEARCH = ["advanced-search", "item-search", "long-text-search", "report"]
ADMINISTRATION = ["user-management", "role-permissions", "login-history"]

ADMIN_ROLE = "Admin"

# role name -> (is_admin, {group: flags})
ROLE_MATRIX = {
    ADMIN_ROLE: (True, {
        "SETUP": "VCEDX", "REFERENCE": "VCEDX", "CATALOGUE": "VCEDX",
        "SEARCH": "VX", "ADMINISTRATION": "VCEDX",
    }),
    "Project Manager": (False, {
        "SETUP": "VCEDX", "REFERENCE": "VX", "CATALOGUE": "VX",
        "SEARCH": "VX", "ADMINISTRATION": "",
    }),
    "Team Leader": (False, {
        "SETUP": "V", "REFERENCE": "VCEX", "CATALOGUE": "VCEDX",
        "SEARCH": "VX", "ADMINISTRATION": "",
    }),
    "Catalogue Engineer": (False, {
        "SETUP": "V", "REFERENCE": "V", "CATALOGUE": "VCE",
        "SEARCH": "VX", "ADMINISTRATION": "",
    }),
}

GROUPS = {
    "SETUP": SETUP, "REFERENCE": REFERENCE, "CATALOGUE": CATALOGUE,
    "SEARCH": SEARCH, "ADMINISTRATION": ADMINISTRATION,
}

FLAG_FIELDS = {
    "V": "can_view", "C": "can_create", "E": "can_edit",
    "D": "can_delete", "X": "can_export",
}


def flags_to_fields(flags):
    return {field: (letter in flags) for letter, field in FLAG_FIELDS.items()}


def seed(Role, Page, RolePermission, reset=False):
    """Idempotent seed. Existing permission rows are only overwritten when reset=True.
    Model classes are passed in so this works from migrations (historical models)."""
    pages = {}
    for route, name in PAGES:
        page = Page.objects.filter(route=route).first()
        if page is None:
            base, n = name, 1
            while Page.objects.filter(name=name).exists():  # name is unique
                n += 1
                name = f"{base} {n}"
            page = Page.objects.create(route=route, name=name)
        pages[route] = page

    # Existing lowercase "admin" role becomes "Admin"
    legacy = Role.objects.filter(name__iexact=ADMIN_ROLE).exclude(name=ADMIN_ROLE).first()
    if legacy and not Role.objects.filter(name=ADMIN_ROLE).exists():
        legacy.name = ADMIN_ROLE
        legacy.save(update_fields=["name"])

    for role_name, (is_admin, group_flags) in ROLE_MATRIX.items():
        role, _ = Role.objects.get_or_create(name=role_name)
        if role.is_admin != is_admin:
            role.is_admin = is_admin
            role.save(update_fields=["is_admin"])
        for group, flags in group_flags.items():
            for route in GROUPS[group]:
                values = flags_to_fields(flags)
                perm, created = RolePermission.objects.get_or_create(
                    role=role, page=pages[route], defaults=values)
                if reset and not created:
                    for k, v in values.items():
                        setattr(perm, k, v)
                    perm.save()
