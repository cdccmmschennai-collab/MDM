"""
Daily target per user and day (UserDailyTarget), used by Daily Production (My Work) and User History.

The target of a day, first match:
  1. the row stored for that day
  2. the latest target set by a TL / admin for an earlier day (a set target applies until the next one)
  3. services.DAILY_PRODUCTION_TARGET

A day's target is stored when the user logs in or works that day (signals.py), so what is set or changed later never
changes the result of a past day. Targets can be set for today or later only.

Project 1101 (auto) has targets of its own (ProjectDailyTarget): only those that were set are stored, 2. and 3. apply.
"""
from collections import defaultdict

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import RolePermission, User
from core.permissions import user_is_admin

from . import services
from .models import ProjectDailyTarget, Team, UserDailyTarget

MAX_TARGET = 9999


def users_with_target(users, auto=False):
    """Ids of the users who work to a daily target: their role has the My Work screen. Not Team Leaders, Project
    Managers and admins: they review the work (also when their role was given that screen)."""
    users = list(users)
    # every user of Project 1101 has My Work
    roles = {u.role_id for u in users if not services.has_tl_role(u)} if auto else set(RolePermission.objects.filter(page__route='my-work', can_view=True).values_list('role_id', flat=True))
    leaders = set(Team.objects.filter(is_active=True, leader__in=[u.pk for u in users])
                  .values_list('leader_id', flat=True))
    return {u.pk for u in users if u.role_id in roles and u.pk not in leaders
            and not services.is_project_manager(u) and not user_is_admin(u)}


class Targets:
    """Targets of some users for the days first..last, read at once."""

    def __init__(self, user_ids, first, last, auto=False):
        self._stored, self._set = {}, defaultdict(list)
        rows = (ProjectDailyTarget.objects.all() if auto
                else UserDailyTarget.objects.filter(Q(date__gte=first) | Q(is_set=True)))
        for t in rows.filter(user__in=user_ids, date__lte=last).order_by('date'):
            self._stored[t.user_id, t.date] = t.target
            if auto or t.is_set:
                self._set[t.user_id].append((t.date, t.target))

    def stored(self, user_id, day):
        return (user_id, day) in self._stored

    def get(self, user_id, day):
        if (user_id, day) in self._stored:
            return self._stored[user_id, day]
        earlier = [target for date, target in self._set[user_id] if date < day]
        return earlier[-1] if earlier else services.DAILY_PRODUCTION_TARGET


def target_for(user, day, auto=False):
    return Targets([user.pk], day, day, auto).get(user.pk, day)


def record(user, day):
    """Stores the day's target of a user who has one, unless it is stored already."""
    if UserDailyTarget.objects.filter(user=user, date=day).exists() or not users_with_target([user]):
        return
    UserDailyTarget.objects.get_or_create(user=user, date=day, defaults={'target': target_for(user, day)})


def can_set(viewer):
    return user_is_admin(viewer) or services.is_team_leader(viewer)


def settable_users(viewer, auto=False):
    """Users whose target the viewer may set. Admin: everyone with a target; Team Leader: those of their teams."""
    users = User.objects.select_related('role').filter(is_active=True).order_by('username')
    if not user_is_admin(viewer):
        users = users.filter(team_membership__team__in=services.led_teams(viewer))
    users = list(users)
    ids = users_with_target(users, auto)
    return [u for u in users if u.pk in ids]


def set_targets(by, user_ids, target, day, auto=False):
    """The target of these users from `day` on, until another one is set for a later day."""
    if not can_set(by):
        raise services.WorkflowError('Only Team Leaders and admins can set daily targets.', status=403)
    if type(target) is not int or not 1 <= target <= MAX_TARGET:
        raise services.WorkflowError(f'The daily target must be a whole number from 1 to {MAX_TARGET}.')
    if day is None:
        raise services.WorkflowError('Dates must be YYYY-MM-DD.')
    if day < timezone.now().date():
        raise services.WorkflowError('The daily target can be set for today or later only.')
    if not isinstance(user_ids, list) or not user_ids:
        raise services.WorkflowError('Select at least one user.')
    allowed = {u.pk: u for u in settable_users(by, auto)}
    if any(type(i) is not int or i not in allowed for i in user_ids):
        raise services.WorkflowError('You cannot set the daily target of one or more of these users.', status=403)
    with transaction.atomic():
        for i in set(user_ids):
            if auto:
                ProjectDailyTarget.objects.update_or_create(user=allowed[i], date=day,
                                                            defaults={'target': target, 'set_by': by})
            else:
                UserDailyTarget.objects.update_or_create(user=allowed[i], date=day,
                                                         defaults={'target': target, 'is_set': True, 'set_by': by})
    return len(set(user_ids))
