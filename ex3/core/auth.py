"""
Login history tracking for SimpleJWT.

Every successful login creates a LoginHistory row whose session_id is stored in the
tokens as the "sid" claim (SimpleJWT copies it into access tokens and rotated refresh
tokens). Logout closes that row; afterwards any token carrying that sid is rejected.
"""
import re
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.core.cache import cache
from django.utils import timezone
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import LoginHistory

SID_CLAIM = 'sid'

# the part of the workflow that Project 1101 uses (approvals, My Work, histories, teams); the rest is for Project 1100
AUTO_PROJECT_WORKFLOW = re.compile(r'^/api/workflow/((tl|pm)/(summary|requests)|history(/export)?|notifications'
                                   r'|my-work/(summary|daily-production|weekly-production|analysis(/[a-z-]+)?)'
                                   r'|user-history(/\d+)?|user-targets|teams'
                                   r'|requests/\d+(/(approve|reject))?)/$')

LAST_SEEN_EVERY = 60        # seconds between two updates of LoginHistory.last_seen_at
# GET requests the pages repeat by themselves (notification bell, edit lock, dashboard and weekly card refresh): not the user working
BACKGROUND_PATHS = ('/api/workflow/notifications/', '/api/workflow/tl/summary/', '/api/workflow/pm/summary/',
                    '/api/workflow/my-work/weekly-production/')


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    ip = forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')
    return ip or None


def user_agent(request):
    return (request.META.get('HTTP_USER_AGENT', '') if request is not None else '')[:255]


def issue_tokens(user, request):
    """
    Tokens for a user who has proved who they are (password or Microsoft sign-in): records the
    successful login and puts its session id in the tokens, so logout and Login History work the same
    for every way of signing in.
    """
    entry = LoginHistory.objects.create(
        user=user, username=user.get_username(),
        status=LoginHistory.STATUS_SUCCESS, session_id=uuid.uuid4(),
        ip_address=client_ip(request), user_agent=user_agent(request))
    refresh = TokenObtainPairSerializer.get_token(user)
    refresh[SID_CLAIM] = str(entry.session_id)
    update_last_login(None, user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token)}


def record_failed_login(request, username, user=None):
    LoginHistory.objects.create(
        user=user, username=(username or '')[:150], status=LoginHistory.STATUS_FAILED,
        ip_address=client_ip(request), user_agent=user_agent(request))


def session_closed(sid):
    """True when the login session behind this sid was logged out."""
    if not sid:
        return False  # tokens issued before tracking existed
    return LoginHistory.objects.filter(session_id=sid, logout_at__isnull=False).exists()


def record_activity(request, sid):
    """Keeps the session's last_seen_at up to date (working hours in User History), at most once a minute."""
    if not sid or request.path.startswith('/api/item-edit-lock/'):
        return
    if request.method == 'GET' and request.path.startswith(BACKGROUND_PATHS):
        return
    if cache.add(f'last-seen:{sid}', 1, LAST_SEEN_EVERY):
        LoginHistory.objects.filter(session_id=sid, logout_at__isnull=True).update(last_seen_at=timezone.now())


class TrackedTokenObtainPairSerializer(TokenObtainPairSerializer):
    """POST /api/token/ - records successful and failed logins."""

    def validate(self, attrs):
        request = self.context.get('request')
        username = (attrs.get(self.username_field) or '')[:150]
        try:
            # super() authenticates and sets self.user; token building is done below
            super(TokenObtainPairSerializer, self).validate(attrs)
        except exceptions.AuthenticationFailed:
            user = get_user_model().objects.filter(**{self.username_field: username}).first()
            record_failed_login(request, username, user)
            raise

        return issue_tokens(self.user, request)


class TrackedTokenRefreshSerializer(TokenRefreshSerializer):
    """POST /api/token/refresh/ - refuses refresh tokens of logged-out sessions."""

    def validate(self, attrs):
        token = RefreshToken(attrs['refresh'])  # raises TokenError -> 401 when invalid
        if session_closed(token.get(SID_CLAIM)):
            raise InvalidToken('Session has been logged out.')
        return super().validate(attrs)


class SessionJWTAuthentication(JWTAuthentication):
    """JWTAuthentication that also rejects access tokens of logged-out sessions."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result:
            if (request.path.startswith('/api/workflow/') and not AUTO_PROJECT_WORKFLOW.match(request.path)
                    and self._is_auto_project(result[1])):
                raise exceptions.PermissionDenied('This page is not part of Project 1101.')
            record_activity(request, result[1].get(SID_CLAIM))
        return result

    @staticmethod
    def _is_auto_project(token):
        from core.project_rules import AUTO_PROJECT
        sid = token.get(SID_CLAIM)
        return bool(sid) and LoginHistory.objects.filter(session_id=sid, project_code=AUTO_PROJECT).exists()

    def get_validated_token(self, raw_token):
        token = super().get_validated_token(raw_token)
        if session_closed(token.get(SID_CLAIM)):
            raise InvalidToken({'detail': 'Session has been logged out.', 'code': 'token_not_valid'})
        return token
