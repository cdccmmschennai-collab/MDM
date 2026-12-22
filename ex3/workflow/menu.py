"""
Workflow screens in the menu (GET /api/user-menu/) without any role setup:

  my-requests       every team member (and anyone who already has requests)
  tl-dashboard      whoever leads an active team: making a user a team's TL is all it takes
  pm-dashboard      users of the Project Manager role (final approval after the TL)
  workflow-history  Team Leaders (their teams only) and Project Managers; admins see every screen anyway

Role Permissions can still grant these screens to a role; the API checks the team assignment in any case.
"""
from core.models import Page

from .models import MaterialChangeRequest, TeamMembership
from .services import is_project_manager, is_team_leader

# the screens themselves (route, name) are listed in core/role_matrix.py (WORKFLOW group)

FULL = {'can_view': True, 'can_create': True, 'can_edit': True, 'can_delete': False, 'can_export': True}


def extra_menu_items(user, present_routes, make_item):
    """Menu entries to add for a non-admin user; make_item(page, flags) builds one (core.views.UserMenuView)."""
    routes = []
    if (TeamMembership.objects.filter(user=user).exists()
            or MaterialChangeRequest.objects.filter(author=user).exists()):
        routes.append('my-requests')
    if is_team_leader(user):
        routes += ['tl-dashboard', 'workflow-history']
    if is_project_manager(user):
        routes += [r for r in ('pm-dashboard', 'workflow-history') if r not in routes]
    routes = [r for r in routes if r not in present_routes]
    if not routes:
        return []
    pages = {p.route: p for p in Page.objects.filter(route__in=routes)}
    return [make_item(pages[r], FULL) for r in routes if r in pages]
