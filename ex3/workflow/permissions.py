from rest_framework import permissions

from core.permissions import IsAdminRole, user_can, user_is_admin
from core.project_rules import is_auto_project

from .services import is_project_manager, is_team_leader

# screens that save a material; an employee needs the same right to save a draft as to save directly
EDITOR_ROUTES = ('item-master-2', 'item-master')


class IsTeamLeaderOrAdmin(permissions.BasePermission):
    """TL dashboard: leaders of an active team (the team assignment is the only thing that decides) and admins."""
    message = 'Only Team Leaders can open the approval dashboard.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user_is_admin(user) or is_team_leader(user)))


class IsProjectManagerOrAdmin(permissions.BasePermission):
    """PM dashboard: users of the Project Manager role, and admins."""
    message = 'Only Project Managers can open the PM approval dashboard.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user_is_admin(user) or is_project_manager(user)))


class IsReviewer(permissions.BasePermission):
    """Approve / reject and workflow history: Team Leaders, Project Managers and admins."""
    message = 'Only Team Leaders and Project Managers can open this.'

    def has_permission(self, request, view):
        return (IsTeamLeaderOrAdmin().has_permission(request, view)
                or IsProjectManagerOrAdmin().has_permission(request, view))


class CanManageTeams(IsAdminRole):
    """Admins. The teams belong to both projects, so in Project 1101 they can only be looked at."""

    def has_permission(self, request, view):
        if is_auto_project(request):
            return request.method in permissions.SAFE_METHODS and user_is_admin(request.user)
        return super().has_permission(request, view)


class CanEditMaterials(permissions.BasePermission):
    """Save / submit a material change: Create or Edit on Material Enrichment (Update), as for a direct save."""
    message = 'You do not have permission to edit materials.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        return any(user_can(request, route, verb) for route in EDITOR_ROUTES for verb in ('create', 'edit'))
