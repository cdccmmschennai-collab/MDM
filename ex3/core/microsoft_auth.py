"""
Sign in with Microsoft (Entra ID), alongside the username/password login.

The browser signs the user in with Microsoft (MSAL popup) and sends the Microsoft ID token here.
This module checks that token (Microsoft's signature, this app as audience, the allowed tenant,
not expired) and finds the matching user of this application. Users are never created here:
an admin creates them and gives them a role, with their Microsoft email in the user's email field
(or the Microsoft sign-in name as username).

Settings (.env): MS_CLIENT_ID (empty = feature off), MS_TENANT_ID (tenant id, or 'organizations').
"""
import re

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model

AUTHORITY = 'https://login.microsoftonline.com/{tenant}'
JWKS_URL = AUTHORITY + '/discovery/v2.0/keys'
ISSUER = 'https://login.microsoftonline.com/{tid}/v2.0'
# Personal Microsoft accounts (outlook.com, hotmail.com) all share this tenant id
CONSUMER_TENANT = '9188040d-6c67-4c5b-b112-36a304b66dad'
GUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)

_jwk_clients = {}


class MicrosoftAuthError(Exception):
    """status 401 = the token is not valid; 403 = valid, but no active user of this application."""

    def __init__(self, message, status=401, username=''):
        super().__init__(message)
        self.status = status
        self.username = username


def client_id():
    return (getattr(settings, 'MS_CLIENT_ID', '') or '').strip()


def tenant():
    return (getattr(settings, 'MS_TENANT_ID', '') or 'organizations').strip()


def enabled():
    return bool(client_id())


def public_config():
    """What the login page needs to open the Microsoft popup (nothing secret)."""
    return {'enabled': enabled(), 'client_id': client_id(), 'authority': AUTHORITY.format(tenant=tenant())}


def _signing_key(token):
    t = tenant()
    if t not in _jwk_clients:
        # caches Microsoft's public keys and refetches when they rotate
        _jwk_clients[t] = jwt.PyJWKClient(JWKS_URL.format(tenant=t), cache_keys=True, lifespan=24 * 3600)
    try:
        return _jwk_clients[t].get_signing_key_from_jwt(token).key
    except jwt.PyJWKClientError as exc:
        raise MicrosoftAuthError(f'Microsoft keys could not be checked: {exc}')


def validate_id_token(token):
    """Microsoft ID token -> its claims. Raises MicrosoftAuthError (401) when anything is wrong."""
    if not enabled():
        raise MicrosoftAuthError('Microsoft sign-in is not configured.', status=404)
    if not token or not isinstance(token, str):
        raise MicrosoftAuthError('Microsoft sign-in token missing.')
    try:
        claims = jwt.decode(
            token, _signing_key(token), algorithms=['RS256'], audience=client_id(),
            options={'require': ['exp', 'iat', 'iss', 'aud', 'tid']}, leeway=60)
    except jwt.ExpiredSignatureError:
        raise MicrosoftAuthError('Microsoft sign-in expired - please sign in again.')
    except jwt.InvalidTokenError as exc:
        raise MicrosoftAuthError(f'Microsoft sign-in token not valid ({exc.__class__.__name__}).')

    tid = str(claims.get('tid') or '').lower()
    configured = tenant().lower()
    if GUID.match(configured):
        if tid != configured:
            raise MicrosoftAuthError('This Microsoft account is not from the allowed organisation.')
    elif configured == 'organizations' and tid == CONSUMER_TENANT:
        raise MicrosoftAuthError('Use your work (organisation) Microsoft account.')
    if claims.get('iss') != ISSUER.format(tid=tid):
        raise MicrosoftAuthError('Microsoft sign-in token has an unexpected issuer.')
    return claims


def find_user(claims):
    """The active user whose email (or username) is the Microsoft sign-in name / email."""
    names = []
    for key in ('preferred_username', 'email', 'upn'):
        value = str(claims.get(key) or '').strip()
        if value and value.lower() not in [n.lower() for n in names]:
            names.append(value)
    if not names:
        raise MicrosoftAuthError('Microsoft account has no email / sign-in name.', status=403)

    User = get_user_model()
    for field in ('email', 'username'):
        for name in names:
            matches = list(User.objects.filter(**{f'{field}__iexact': name})[:2])
            if len(matches) > 1:
                raise MicrosoftAuthError(f'More than one user has {field} {name} - ask an admin to fix it.',
                                         status=403, username=name)
            if matches:
                if not matches[0].is_active:
                    raise MicrosoftAuthError('This account is disabled.', status=403, username=name)
                return matches[0]
    raise MicrosoftAuthError(f'No account for {names[0]} in this application - ask an admin to add it.',
                             status=403, username=names[0])
