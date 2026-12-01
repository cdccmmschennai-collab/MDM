"""
Login history tracking for SimpleJWT.

Every successful login creates a LoginHistory row whose session_id is stored in the
tokens as the "sid" claim (SimpleJWT copies it into access tokens and rotated refresh
tokens). Logout closes that row; afterwards any token carrying that sid is rejected.
"""
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import LoginHistory

SID_CLAIM = 'sid'


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    ip = forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')
    return ip or None


def user_agent(request):
    return (request.META.get('HTTP_USER_AGENT', '') if request is not None else '')[:255]


def session_closed(sid):
    """True when the login session behind this sid was logged out."""
    if not sid:
        return False  # tokens issued before tracking existed
    return LoginHistory.objects.filter(session_id=sid, logout_at__isnull=False).exists()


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
            LoginHistory.objects.create(
                user=user, username=username, status=LoginHistory.STATUS_FAILED,
                ip_address=client_ip(request), user_agent=user_agent(request))
            raise

        entry = LoginHistory.objects.create(
            user=self.user, username=getattr(self.user, self.username_field),
            status=LoginHistory.STATUS_SUCCESS, session_id=uuid.uuid4(),
            ip_address=client_ip(request), user_agent=user_agent(request))

        refresh = self.get_token(self.user)
        refresh[SID_CLAIM] = str(entry.session_id)
        update_last_login(None, self.user)
        return {'refresh': str(refresh), 'access': str(refresh.access_token)}


class TrackedTokenRefreshSerializer(TokenRefreshSerializer):
    """POST /api/token/refresh/ - refuses refresh tokens of logged-out sessions."""

    def validate(self, attrs):
        token = RefreshToken(attrs['refresh'])  # raises TokenError -> 401 when invalid
        if session_closed(token.get(SID_CLAIM)):
            raise InvalidToken('Session has been logged out.')
        return super().validate(attrs)


class SessionJWTAuthentication(JWTAuthentication):
    """JWTAuthentication that also rejects access tokens of logged-out sessions."""

    def get_validated_token(self, raw_token):
        token = super().get_validated_token(raw_token)
        if session_closed(token.get(SID_CLAIM)):
            raise InvalidToken({'detail': 'Session has been logged out.', 'code': 'token_not_valid'})
        return token
