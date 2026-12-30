"""
Default roles, screens (pages) and the permission matrix.

Used by migration 0003_seed_roles_pages and the `seed_roles` management command.
Flags: V=view, C=create, E=edit, D=delete, X=export.
Admins can change every flag afterwards in the Role Permissions screen.
"""

# (route, display name) - route must equal the Angular route AND the API prefix
# Old "Master" screens end in " (Old)" (menu "Master Old", hidden in the app); the former "Master 1" screens
# are the "Master" menu (see migration 0026_rename_master_menus).
PAGES = [
    ("uoms", "UOM Master (Old)"),
    ("attributes", "Attribute Master (Old)"),
    ("attributevalues", "Attribute Values Units"),
    ("manufacturer-details", "Manufacturer Details (Old)"),
    ("manufacturer-profile", "Manufacturer Profile"),
    ("discipline", "Discipline (Old)"),
    ("item-category", "Item Category"),
    ("value-master", "Value Master (Old)"),
    ("manufacturer-reference", "Manufacturer Reference (Old)"),
    ("noun-master", "Noun Master (Old)"),
    ("modifier-master", "Modifier Master (Old)"),
    ("project-configuration", "Project Configuration"),
    ("template-master", "Template Master"),
    ("classification-value", "Classification Value (Old)"),
    ("classification-master", "Classification Master (Old)"),
    ("material-group", "Material Group (Old)"),
    ("item-source", "Item Source (Old)"),
    # names of a new database until migration 0037 renames them to "Material Enrichment Old" and "Material Enrichment";
    # not changed here: migration 0011 sets these two and Page.name is unique
    ("item-master", "Material Enrichment"),
    ("item-master-2", "Material Enrichment Update"),
    ("data-source", "Data Source (Old)"),
    ("uom-master-1", "UOM Master"),
    ("attribute-master-1", "Attribute Master"),
    ("discipline-1", "Discipline"),
    ("value-master-1", "Value Master"),
    ("noun-master-1", "Noun Master"),
    ("modifier-master-1", "Modifier Master"),
    ("material-group-1", "Material Group"),
    ("item-source-1", "Client Source Data"),
    ("data-source-1", "Data Source"),
    ("manufacturer-details-1", "Manufacturer Details"),
    ("manufacturer-reference-1", "Manufacturer Reference"),
    ("classification-value-1", "Classification Value"),
    ("classification-master-1", "Classification Master"),
    ("advanced-search", "Search (MFR & Long Text)"),
    ("item-search", "Classification Value Search"),
    ("long-text-search", "Long Text Search"),
    ("report", "Report"),
    ("user-management", "User Management"),
    ("role-permissions", "Role Permissions"),
    ("login-history", "Login History"),
    # Employee -> Team Leader approval (workflow app). Access follows the team assignment, not these flags:
    # a team's TL gets TL Approvals, a team member My Material Requests (workflow/menu.py); admins see all.
    ("my-requests", "My Material Requests"),
    ("tl-dashboard", "TL Approvals"),
    ("pm-dashboard", "PM Approvals"),       # Project Manager role: final approval after the TL (workflow/menu.py)
    ("class-assignment", "Class"),          # discipline TLs assign classes to their team (PM: view only)
    ("team-management", "Team Management"),
    ("workflow-history", "Workflow History"),
    ("user-history", "User History"),        # same people as Workflow History
    # My Work: landing dashboard of the "user" role and the screens behind its cards (USER_DASHBOARD_ROUTES)
    ("my-work", "My Work"),
    ("new-material-request", "New Material Request"),
    ("all-materials", "All Materials"),
    ("audit-trail", "Returned Items"),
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
WORKFLOW = ["my-requests", "tl-dashboard", "pm-dashboard", "class-assignment", "team-management", "workflow-history",
            "user-history"]
# Granted to the "user" role by migration 0027. Left out of the admin menu (core/views.py UserMenuView): a role that
# has my-work in its menu lands on it after login.
USER_DASHBOARD_ROUTES = ["my-work", "new-material-request", "all-materials", "audit-trail"]

ADMIN_ROLE = "Admin"

# role name -> (is_admin, {group: flags})
ROLE_MATRIX = {
    ADMIN_ROLE: (True, {
        "SETUP": "VCEDX", "REFERENCE": "VCEDX", "CATALOGUE": "VCEDX",
        "SEARCH": "VX", "ADMINISTRATION": "VCEDX",
        "WORKFLOW": "VCEDX", "USER_DASHBOARD": "",
    }),
    "Project Manager": (False, {
        "SETUP": "VCEDX", "REFERENCE": "VX", "CATALOGUE": "VX",
        "SEARCH": "VX", "ADMINISTRATION": "",
        "WORKFLOW": "", "USER_DASHBOARD": "",
    }),
    "Team Leader": (False, {
        "SETUP": "V", "REFERENCE": "VCEX", "CATALOGUE": "VCEDX",
        "SEARCH": "VX", "ADMINISTRATION": "",
        "WORKFLOW": "", "USER_DASHBOARD": "",
    }),
    "Catalogue Engineer": (False, {
        "SETUP": "V", "REFERENCE": "V", "CATALOGUE": "VCE",
        "SEARCH": "VX", "ADMINISTRATION": "",
        "WORKFLOW": "", "USER_DASHBOARD": "",
    }),
}

GROUPS = {
    "SETUP": SETUP, "REFERENCE": REFERENCE, "CATALOGUE": CATALOGUE,
    "SEARCH": SEARCH, "ADMINISTRATION": ADMINISTRATION, "WORKFLOW": WORKFLOW,
    "USER_DASHBOARD": USER_DASHBOARD_ROUTES,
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
