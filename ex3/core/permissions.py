from urllib.parse import urlparse

from rest_framework import permissions

from core.models import RolePermission

# Viewset action / HTTP method -> permission verb
ACTION_TO_VERB = {
    'list': 'view',
    'retrieve': 'view',
    'metadata': 'view',
    'create': 'create',
    'update': 'edit',
    'partial_update': 'edit',
    'destroy': 'delete',
    'delete_all': 'delete',
    'export': 'export',
}
METHOD_TO_VERB = {
    'GET': 'view',
    'HEAD': 'view',
    'OPTIONS': 'view',
    'POST': 'create',
    'PUT': 'edit',
    'PATCH': 'edit',
    'DELETE': 'delete',
}
VERB_TO_FIELD = {
    'view': 'can_view',
    'create': 'can_create',
    'edit': 'can_edit',
    'delete': 'can_delete',
    'export': 'can_export',
}


def user_is_admin(user):
    """Superusers and users whose role has is_admin=True get full access."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = getattr(user, 'role', None)
    return bool(role and role.is_admin)


def get_role_perm(request, route):
    """RolePermission row for the request user's role and a page route (cached per request)."""
    cache = getattr(request, '_role_perm_cache', None)
    if cache is None:
        cache = {}
        setattr(request, '_role_perm_cache', cache)
    if route not in cache:
        role_id = getattr(request.user, 'role_id', None)
        cache[route] = (
            RolePermission.objects.filter(role_id=role_id, page__route=route).first()
            if role_id and route else None
        )
    return cache[route]


def user_can(request, route, verb):
    from core.project_rules import allows, is_auto_project
    if is_auto_project(request):        # Project 1101 has its own rules, also for Admins
        return allows(request, route, verb)
    return role_can(request, route, verb)


def role_can(request, route, verb):
    """The right given by the user's role, whatever the project."""
    if user_is_admin(request.user):
        return True
    perm = get_role_perm(request, route)
    field = VERB_TO_FIELD.get(verb)
    return bool(perm and field and getattr(perm, field, False))


class PagePermission(permissions.BasePermission):
    """
    Role-based screen permission.

    - Unauthenticated users are denied.
    - Superusers / admin roles (Role.is_admin) are allowed everything.
    - Otherwise the user's RolePermission row for the screen decides.

    Screen (page route) resolution, first match wins:
      1. view.get_page_route(request)  -> str or list of str
      2. view.page_route               -> str or list of str (any one route is enough)
      3. second URL segment, e.g. /api/uoms/5/ -> "uoms"

    Verb resolution, first match wins:
      1. view.get_required_action(request)
      2. view.required_action          -> 'view'|'create'|'edit'|'delete'|'export'
      3. viewset action (list, create, delete_all, ...)
      4. HTTP method
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        from core.project_rules import is_auto_project
        if user_is_admin(user) and not is_auto_project(request):
            return True

        routes = self._routes(request, view)
        verb = self._verb(request, view)
        if not routes or not verb:
            return False
        return any(user_can(request, route, verb) for route in routes)

    @staticmethod
    def _routes(request, view):
        if hasattr(view, 'get_page_route'):
            routes = view.get_page_route(request)
        else:
            routes = getattr(view, 'page_route', None)
        if routes is None:
            parts = urlparse(request.path).path.strip('/').split('/')
            routes = parts[1] if len(parts) > 1 else None
        if not routes:
            return []
        return [routes] if isinstance(routes, str) else list(routes)

    @staticmethod
    def _verb(request, view):
        if hasattr(view, 'get_required_action'):
            verb = view.get_required_action(request)
            if verb:
                return verb
        verb = getattr(view, 'required_action', None)
        if verb:
            return verb
        action = getattr(view, 'action', None)
        if action:
            # Unknown custom actions are denied rather than guessed
            return ACTION_TO_VERB.get(action)
        return METHOD_TO_VERB.get(request.method)


class IsAdminRole(permissions.BasePermission):
    """Only superusers or users with an admin role."""

    def has_permission(self, request, view):
        from core.project_rules import is_auto_project
        return user_is_admin(request.user) and not is_auto_project(request)
