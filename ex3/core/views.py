from datetime import timedelta

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.generics import ListAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from core.auth import SID_CLAIM, TrackedTokenObtainPairSerializer, TrackedTokenRefreshSerializer
from core.models import LoginHistory, Page, Role, RolePermission, User
from core.permissions import PagePermission, user_is_admin
from core.role_matrix import PAGES, USER_DASHBOARD_ROUTES
from core.serializers import (
    AssignUsersSerializer, LoginHistorySerializer, MyAccountSerializer, PageSerializer, PasswordResetSerializer,
    RolePermissionRowSerializer, RoleSerializer, UserSerializer,
)

FLAGS = ['can_view', 'can_create', 'can_edit', 'can_delete', 'can_export']

# Menu order = screen order in role_matrix.PAGES (e.g. Material Enrichment Update right after Material Enrichment);
# pages not listed there come last, by id.
MENU_ORDER = {route: i for i, (route, _) in enumerate(PAGES)}


def menu_key(page):
    return (MENU_ORDER.get(page.route, len(MENU_ORDER)), page.id)


class UserMenuView(APIView):
    """Screens the logged-in user may open, with the allowed actions for each."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        from core import project_rules
        if project_rules.is_auto_project(request):      # Project 1101: the same screens for every user
            return Response(project_rules.menu(request))

        def item(page, flags):
            return {
                'name': page.name,
                'url': page.route,
                'permissions': {
                    'view': flags['can_view'],
                    'create': flags['can_create'],
                    'edit': flags['can_edit'],
                    'delete': flags['can_delete'],
                    'export': flags['can_export'],
                },
            }

        if user_is_admin(user):
            full = {f: True for f in FLAGS}
            # My Work and its screens are the "user" role's dashboard, not part of the admin menu
            pages = Page.objects.exclude(route__in=USER_DASHBOARD_ROUTES)
            return Response([item(p, full) for p in sorted(pages, key=menu_key)])

        role_id = getattr(user, 'role_id', None)
        items = []
        if role_id:
            perms = (RolePermission.objects.filter(role_id=role_id, can_view=True)
                     .select_related('page'))
            perms = sorted(perms, key=lambda p: menu_key(p.page))
            items = [item(p.page, {f: getattr(p, f) for f in FLAGS}) for p in perms]
        # Workflow screens follow the team assignment, not the role: a team's Team Leader gets the TL Approvals
        # dashboard, a team member gets My Material Requests (workflow/menu.py). Nothing is added otherwise.
        from workflow.menu import extra_menu_items
        items += extra_menu_items(user, {i['url'] for i in items}, item)
        return Response(items)


class MeView(APIView):
    """Basic profile of the logged-in user (username, role)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from workflow.services import is_team_leader
        user = request.user
        return Response({
            'id': user.id,
            'username': user.username,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'role': user.role.name if user.role else None,
            'is_admin': user_is_admin(user),
            'is_team_leader': is_team_leader(user),     # leads an active team (Team Management)
            'employee_id': user.employee_id,
            'last_login': user.last_login,  # set at each login (shown in the profile menu)
        })


class ProjectCodeView(APIView):
    """
    POST /api/project-code/ {project_code} - second step of the login, for every user: the code must be the one of
    a saved Project Configuration. It opens the application; what the user may do there still follows the role.
    The code is kept on the login session: Project 1101 has its own screens and rights (core/project_rules.py).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from library.models import ProjectConfiguration
        code = str(request.data.get('project_code') or '').strip()
        if not code:
            return Response({'detail': 'Project Code is required.'}, status=status.HTTP_400_BAD_REQUEST)
        project = ProjectConfiguration.objects.filter(project_code=code).first()
        if project is None:
            return Response({'detail': 'Invalid Project Code. Please try again.'},
                            status=status.HTTP_400_BAD_REQUEST)
        sid = request.auth.get(SID_CLAIM) if hasattr(request.auth, 'get') else None
        if sid:
            LoginHistory.objects.filter(session_id=sid).update(project_code=project.project_code)
        return Response({'project_code': project.project_code, 'client_name': project.client_name})


class MyAccountView(APIView):
    """My Profile and Account Settings (profile menu, every role): GET / PATCH the logged-in user's own account."""
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _data(user):
        from library.models import DisciplineMaster
        return {**MyAccountSerializer(user).data,
                'discipline_options': list(DisciplineMaster.objects.order_by('discipline').values('id', 'discipline'))}

    def get(self, request):
        return Response(self._data(request.user))

    def patch(self, request):
        ser = MyAccountSerializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return Response(self._data(ser.save()))


class MyLoginHistoryView(ListAPIView):
    """Login history link in Account Settings (every role): the user's own logins, latest first."""
    class Pagination(PageNumberPagination):
        page_size = 25
        page_size_query_param = 'page_size'
        max_page_size = 100

    serializer_class = LoginHistorySerializer
    permission_classes = [IsAuthenticated]
    pagination_class = Pagination

    def get_queryset(self):
        return (LoginHistory.objects.filter(user=self.request.user, status=LoginHistory.STATUS_SUCCESS)
                .select_related('user__role').order_by('-login_at', '-id'))


class PageViewSet(viewsets.ReadOnlyModelViewSet):
    """All screens, used to build the permission grid."""
    queryset = Page.objects.order_by('id')
    serializer_class = PageSerializer
    permission_classes = [PagePermission]
    page_route = 'role-permissions'


class UserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                  mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """User Management screen. DELETE deactivates instead of removing the user."""
    queryset = User.objects.select_related('role').order_by('username')
    serializer_class = UserSerializer
    permission_classes = [PagePermission]
    page_route = 'user-management'

    def get_queryset(self):
        qs = super().get_queryset()
        role = self.request.query_params.get('role')
        if role:
            qs = qs.filter(role_id=role)
        return qs

    def _protect_superuser(self, user):
        # Only a superuser may change another superuser account
        if user.is_superuser and not self.request.user.is_superuser:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('Only a superuser can change a superuser account.')

    def perform_update(self, serializer):
        user = serializer.instance
        self._protect_superuser(user)
        if user.pk == self.request.user.pk:
            if serializer.validated_data.get('is_active') is False:
                raise_bad_request('You cannot deactivate your own account.')
            if 'role' in serializer.validated_data and not self.request.user.is_superuser:
                new_role = serializer.validated_data['role']
                if not (new_role and new_role.is_admin):
                    raise_bad_request('You cannot remove your own Admin role.')
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        self._protect_superuser(user)
        if user.pk == request.user.pk:
            return Response({'detail': 'You cannot deactivate your own account.'},
                            status=status.HTTP_400_BAD_REQUEST)
        user.is_active = False
        user.save(update_fields=['is_active'])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        user = self.get_object()
        self._protect_superuser(user)
        ser = PasswordResetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            validate_password(ser.validated_data['password'], user)
        except DjangoValidationError as exc:
            return Response({'password': list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(ser.validated_data['password'])
        user.save(update_fields=['password'])
        return Response({'detail': 'Password updated.'})

    def get_required_action(self, request):
        return 'edit' if self.action == 'reset_password' else None


class RoleViewSet(viewsets.ModelViewSet):
    """Role Permissions screen: roles, their permission grid and their members."""
    serializer_class = RoleSerializer
    permission_classes = [PagePermission]
    page_route = 'role-permissions'

    def get_queryset(self):
        return Role.objects.annotate(user_count=Count('user')).order_by('id')

    def get_required_action(self, request):
        return {
            'permissions': 'view' if request.method == 'GET' else 'edit',
            'users': 'view',
            'assign_users': 'edit',
        }.get(self.action)

    def destroy(self, request, *args, **kwargs):
        role = self.get_object()
        if role.user_count:
            return Response({'detail': f'Role "{role.name}" still has {role.user_count} user(s). '
                                       'Move them to another role first.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if role.is_admin and not Role.objects.filter(is_admin=True).exclude(pk=role.pk).exists():
            return Response({'detail': 'You cannot delete the last admin role.'},
                            status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)

    def perform_update(self, serializer):
        role = serializer.instance
        if (role.is_admin and serializer.validated_data.get('is_admin') is False
                and not Role.objects.filter(is_admin=True).exclude(pk=role.pk).exists()):
            raise_bad_request('At least one role must stay an admin role.')
        serializer.save()

    @action(detail=True, methods=['get', 'put'])
    def permissions(self, request, pk=None):
        role = self.get_object()
        if request.method == 'PUT':
            ser = RolePermissionRowSerializer(data=request.data, many=True)
            ser.is_valid(raise_exception=True)
            valid_pages = set(Page.objects.values_list('id', flat=True))
            with transaction.atomic():
                for row in ser.validated_data:
                    if row['page_id'] not in valid_pages:
                        continue
                    RolePermission.objects.update_or_create(
                        role=role, page_id=row['page_id'],
                        defaults={f: row[f] for f in FLAGS})

        existing = {p.page_id: p for p in RolePermission.objects.filter(role=role)}
        rows = []
        for page in Page.objects.order_by('id'):
            perm = existing.get(page.id)
            rows.append({
                'page_id': page.id, 'page_name': page.name, 'page_route': page.route,
                **{f: bool(perm and getattr(perm, f)) for f in FLAGS},
            })
        return Response(rows)

    @action(detail=True, methods=['get'])
    def users(self, request, pk=None):
        role = self.get_object()
        users = User.objects.filter(role=role).select_related('role').order_by('username')
        return Response(UserSerializer(users, many=True).data)

    @action(detail=True, methods=['post'], url_path='assign-users')
    def assign_users(self, request, pk=None):
        role = self.get_object()
        ser = AssignUsersSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ids = set(ser.validated_data['user_ids'])
        if (request.user.pk in ids and not role.is_admin and not request.user.is_superuser):
            return Response({'detail': 'You cannot remove your own Admin role.'},
                            status=status.HTTP_400_BAD_REQUEST)
        updated = User.objects.filter(pk__in=ids).update(role=role)
        return Response({'detail': f'{updated} user(s) assigned to {role.name}.', 'updated': updated})


class LoginView(TokenObtainPairView):
    """POST /api/token/ - issues tokens and records the login attempt."""
    serializer_class = TrackedTokenObtainPairSerializer


class RefreshView(TokenRefreshView):
    """POST /api/token/refresh/ - refuses tokens of logged-out sessions."""
    serializer_class = TrackedTokenRefreshSerializer


class LogoutView(APIView):
    """
    POST /api/logout/ {refresh, reason} - closes the login session on the server.
    Always 204 so the browser can clear its tokens whatever the token state.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        try:
            sid = RefreshToken(request.data.get('refresh') or '').get(SID_CLAIM)
        except TokenError:
            sid = None  # expired or garbage token: nothing to close
        if sid:
            reason = request.data.get('reason')
            if reason not in (LoginHistory.REASON_MANUAL, LoginHistory.REASON_EXPIRED):
                reason = LoginHistory.REASON_MANUAL
            LoginHistory.objects.filter(session_id=sid, logout_at__isnull=True).update(
                logout_at=timezone.now(), logout_reason=reason)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LoginHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Login History screen (read-only).
    Filters: ?user=<id> ?username=<text> ?status=success|failed ?from=YYYY-MM-DD ?to=YYYY-MM-DD
    Without from/to the last 30 days are returned; at most MAX_ROWS rows.
    """
    serializer_class = LoginHistorySerializer
    permission_classes = [PagePermission]
    page_route = 'login-history'
    MAX_ROWS = 5000

    def get_queryset(self):
        qs = LoginHistory.objects.select_related('user__role').order_by('-login_at')
        if self.action != 'list':
            return qs
        params = self.request.query_params
        if params.get('user', '').isdigit():
            qs = qs.filter(user_id=params['user'])
        if params.get('username'):
            qs = qs.filter(username__icontains=params['username'])
        if params.get('status') in (LoginHistory.STATUS_SUCCESS, LoginHistory.STATUS_FAILED):
            qs = qs.filter(status=params['status'])
        date_from = parse_date(params.get('from') or '')
        date_to = parse_date(params.get('to') or '')
        if not date_from and not date_to:
            date_from = timezone.now().date() - timedelta(days=30)
        if date_from:
            qs = qs.filter(login_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(login_at__date__lte=date_to)
        return qs[:self.MAX_ROWS]


def raise_bad_request(message):
    from rest_framework.exceptions import ValidationError
    raise ValidationError({'detail': message})


class MicrosoftLoginView(APIView):
    """
    Sign in with Microsoft (core/microsoft_auth.py), alongside POST /api/token/.
    GET  /api/auth/microsoft/            -> {enabled, client_id, authority} for the login page
    POST /api/auth/microsoft/ {id_token} -> {access, refresh}, same tokens and Login History as /api/token/
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from core import microsoft_auth
        return Response(microsoft_auth.public_config())

    def post(self, request):
        from core import microsoft_auth
        from core.auth import issue_tokens, record_failed_login
        try:
            claims = microsoft_auth.validate_id_token(request.data.get('id_token'))
            user = microsoft_auth.find_user(claims)
        except microsoft_auth.MicrosoftAuthError as exc:
            if exc.status == 403:
                record_failed_login(request, exc.username)
            return Response({'detail': str(exc)}, status=exc.status)
        return Response(issue_tokens(user, request))
