"""
Which project a login session has opened (second step of the login, ProjectCodeView) and what Project 1101
(MM Auto Generate) shows and allows.

The project code is kept on the server, on the session's LoginHistory row (the "sid" claim of its tokens). A session
of any other project, or one without a project code, follows the role permissions exactly as before: every function
here then says "no special project" and the callers go on as they did.

Project 1101, for every user (Admins included):
  - only the screens of MENU, whatever the role;
  - master screens are shared with Project 1100, so they are view only here;
  - Class: view for everyone, add / edit for Admins;
  - exports follow the user's own role rights;
  - workflow (WORKFLOW_PAGES): the screens of the user's role, as in Project 1100 (workflow/menu.py). The teams belong
    to both projects: view only here. Class assignment stays in Project 1100: it hands out the client's materials.
"""
AUTO_PROJECT = '1101'

# (route, name shown in the menu), in menu order
MASTER_PAGES = [
    ('uom-master-1', 'UOM Master'),
    ('attribute-master-1', 'Attribute Master'),
    ('discipline-1', 'Discipline'),
    ('value-master-1', 'Value Master'),
    ('noun-master-1', 'Noun Master'),
    ('modifier-master-1', 'Modifier Master'),
    ('material-group-1', 'Material Group'),
    ('data-source-1', 'Data Source'),
    ('manufacturer-details-1', 'Manufacturer Details'),
]
WORK_PAGES = [('my-work', 'My Work'), ('enrichment-queue', 'Material Code Generation'),
              ('item-master-2', 'Material Enrichment Update'), ('my-drafts', 'My Drafts'),
              ('all-drafts', 'All Drafts'),
              ('submitted-items', 'Submitted Items'), ('all-materials', 'All Materials'),
              ('returned-items', 'Returned Items'), ('my-status', 'My Status'), ('daily-production', 'Daily Production'),
              ('missing-attributes', 'Missing Attributes'), ('unchanged-submissions', 'Unchanged Submissions'),
              ('basic-text-enrichment', 'Basic Text Enrichment'), ('mandatory-pending', 'Mandatory Attributes Pending')]
REFERENCE_PAGE = ('manufacturer-reference-1', 'Manufacturer Reference')     # the project's own references, not a master
CLASS_PAGE = ('class-master', 'Class')
SEARCH_PAGES = [('advanced-search', 'Search (MFR & Long Text)'), ('item-search', 'Classification Value Search')]
# the workflow screens of Project 1100, here with the requests of Project 1101 (workflow/project_materials.py)
WORKFLOW_PAGES = [('my-requests', 'My Material Requests'), ('tl-dashboard', 'TL Approvals'),
                  ('pm-dashboard', 'PM Approvals'), ('team-management', 'Team Management'),
                  ('workflow-history', 'Workflow History'), ('user-history', 'User History')]
MENU = [*WORK_PAGES, *MASTER_PAGES, REFERENCE_PAGE, CLASS_PAGE, *SEARCH_PAGES]

# API of the project's own materials (library/project_views.py). The Project 1100 material APIs use the page routes
# item-master / item-master-2 and stay closed: item-master-2 is a screen here, not an API right.
MATERIAL_API = 'project-materials'

VERBS = ('view', 'create', 'edit', 'delete', 'export')


def session_project(request):
    """Project code opened by the request's login session, or None. One query per request."""
    django_request = getattr(request, '_request', request)
    if not hasattr(django_request, '_session_project'):
        from core.auth import SID_CLAIM
        from core.models import LoginHistory
        token = getattr(request, 'auth', None)
        sid = token.get(SID_CLAIM) if hasattr(token, 'get') else None
        django_request._session_project = (
            LoginHistory.objects.filter(session_id=sid).values_list('project_code', flat=True).first() if sid else None)
    return django_request._session_project


def is_auto_project(request):
    return session_project(request) == AUTO_PROJECT


def _verbs(request, route):
    """What the user may do on one page route in Project 1101."""
    from core.permissions import role_can, user_is_admin
    allowed = set()
    if route in dict(MASTER_PAGES) or route in dict(SEARCH_PAGES):
        allowed = {'view'}
        if role_can(request, route, 'export'):
            allowed.add('export')
    elif route == 'data-source':                 # the Excel export of Data Source is registered under the old route
        allowed = {'export'} if role_can(request, 'data-source-1', 'export') else set()
    elif route in (REFERENCE_PAGE[0], 'classification-master'):   # classification-master: attributes of the item search
        allowed = {'view'}
    elif route == CLASS_PAGE[0]:
        allowed = {'view', 'create', 'edit'} if user_is_admin(request.user) else {'view'}
    elif route == 'my-work':                     # the counts behind My Work (workflow/project_work.py)
        allowed = {'view'}
    elif route == MATERIAL_API:
        allowed = {'view', 'create', 'edit', 'delete'}        # delete: own drafts only (ProjectMaterialViewSet)
    return allowed


def allows(request, route, verb):
    return verb in _verbs(request, route)


def _workflow_pages(user):
    """The workflow screens of the user's own role; the API checks the same (workflow/permissions.py)."""
    from core.permissions import user_is_admin
    from workflow.models import MaterialChangeRequest, TeamMembership
    from workflow.services import is_project_manager, is_team_leader
    admin = user_is_admin(user)
    leads, manages = admin or is_team_leader(user), admin or is_project_manager(user)
    takes_part = (admin or TeamMembership.objects.filter(user=user).exists() or MaterialChangeRequest.objects.filter(
        author=user, project_material__isnull=False).exists())
    shown = {'my-requests': takes_part, 'tl-dashboard': leads, 'pm-dashboard': manages, 'team-management': admin,
             'workflow-history': leads or manages, 'user-history': leads or manages}
    return [(route, name) for route, name in WORKFLOW_PAGES if shown[route]]


def menu(request):
    """Menu of Project 1101 in the format of GET /api/user-menu/."""
    work = {route for route, _ in WORK_PAGES}
    items = []
    for route, name in MENU:
        verbs = {'view', 'create', 'edit'} if route in work else _verbs(request, route)
        items.append({'name': name, 'url': route, 'permissions': {v: v in verbs for v in VERBS}})
    for route, name in _workflow_pages(request.user):
        verbs = {'view'} if route == 'team-management' else set(VERBS) - {'delete'}
        items.append({'name': name, 'url': route, 'permissions': {v: v in verbs for v in VERBS}})
    return items
