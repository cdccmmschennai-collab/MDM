"""
Editing lock of one material code (Material Enrichment Update).

The same material can be open more than once ("Material Enrichment Update", "... Update 2", other browser
tabs, other users). Only one of those copies may edit it; the others are view-only.

Each open copy has its own random token. The lock row (one per material code) belongs to the token that
started editing. The page renews it while it is open; a lock that is not renewed (browser crashed, computer
off) ends by itself after LOCK_SECONDS, so nobody stays locked out.
"""
import logging
from datetime import timedelta

from django.db import ProgrammingError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import PagePermission, user_can

from .models import MaterialEditLock

logger = logging.getLogger(__name__)

LOCK_SECONDS = 120      # the page renews every 20 s (a browser may slow a hidden tab down to once a minute)
PAGE_ROUTE = 'item-master-2'


def _safe(func):
    """Before migration 0014 has been run there is no lock table: editing works as it did without locks."""
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ProgrammingError as exc:
            if getattr(exc.__cause__, 'sqlstate', None) != '42P01':     # 42P01 = table does not exist
                raise
            logger.warning('Editing locks are off: run "manage.py migrate library"')
            return None
    return wrapper


@_safe
def acquire(item_code, token, user):
    """Take or renew the lock. Returns None, or the lock row of the other copy that is editing."""
    with transaction.atomic():
        now = timezone.now()
        values = {'token': token, 'user': user, 'expires_at': now + timedelta(seconds=LOCK_SECONDS)}
        lock, created = (MaterialEditLock.objects.select_for_update(of=('self',))
                         .get_or_create(item_code=item_code, defaults={**values, 'started_at': now}))
        if created:
            return None
        if lock.token != token:
            if lock.expires_at > now:
                return lock
            lock.started_at = now       # expired: taken over
        for name, value in values.items():
            setattr(lock, name, value)
        lock.save()
    return None


@_safe
def held_by_other(item_code, token):
    """The live lock of another copy, or None."""
    return (MaterialEditLock.objects.select_related('user')
            .filter(item_code=item_code, expires_at__gt=timezone.now()).exclude(token=token).first())


@_safe
def release(item_code, token):
    """Only the owner can release; expired leftovers are removed at the same time."""
    MaterialEditLock.objects.filter(item_code=item_code, token=token).delete()
    MaterialEditLock.objects.filter(expires_at__lt=timezone.now() - timedelta(days=1)).delete()


def save_conflict(request, item_code):
    """
    For saving an enriched item: a 409 response if another copy is editing the material, else None.
    Only requests that carry edit_token (Material Enrichment Update) are checked.
    """
    token = str(request.data.get('edit_token') or '')
    if not token or not item_code:
        return None
    lock = acquire(str(item_code), token[:64], request.user)
    if lock is None:
        return None
    who = 'you' if lock.user_id == request.user.id else lock.user.username
    return Response({'error': f'This material code is already being edited by {who} in Material Enrichment '
                              'Update. Your changes were not saved.'}, status=status.HTTP_409_CONFLICT)


class MaterialEditLockAPIView(APIView):
    """
    GET  item-edit-lock/?item_code=&token=        is another copy editing this material?
    POST item-edit-lock/          {item_code, token}    start editing / renew
    POST item-edit-lock/release/  {item_code, token}    stop editing

    Answer: {locked, by_me, by}. locked = another copy has it; by_me = that copy is the same user's.
    """
    permission_classes = [PagePermission]
    page_route = PAGE_ROUTE

    def get_required_action(self, request):
        if request.method != 'POST':
            return 'view'
        return 'edit' if user_can(request, PAGE_ROUTE, 'edit') else 'create'    # same as the Save buttons

    def get(self, request, action=None):
        return self._answer(request, request.query_params, held_by_other)

    def post(self, request, action='acquire'):
        if action == 'release':
            return self._answer(request, request.data, release)
        return self._answer(request, request.data, lambda code, token: acquire(code, token, request.user))

    @staticmethod
    def _answer(request, data, run):
        item_code = str(data.get('item_code') or '').strip()
        token = str(data.get('token') or '').strip()
        if not 0 < len(item_code) <= 18 or not 0 < len(token) <= 64:
            return Response({'error': 'item_code and token are required'}, status=status.HTTP_400_BAD_REQUEST)
        lock = run(item_code, token)
        return Response({
            'locked': lock is not None,
            'by_me': lock is not None and lock.user_id == request.user.id,
            'by': lock.user.username if lock is not None else '',
        })
