"""
User History (Workflow > Audit & History): one row per user and day, for each day the user logged in or did something
in the workflow. Read only: worked out from what is already recorded, so nothing is stored twice.

  login / logout    core LoginHistory
  working hours     time logged in that day; sessions open at the same time are counted once. A session closed without
                    Logout (browser tab closed) ends at its last use (LoginHistory.last_seen_at)
  daily target      the target of that user on that day (daily_targets.py), as in Daily Production (My Work)
  completed work    those users: materials first submitted that day (as Daily Production);
                    everybody else: requests they approved or rejected that day
  pending work      what is left of the daily target
  activity          WorkflowEvent rows of which the user is the actor

Project 1101 (auto): its own logins, daily targets, requests and materials only (project_work.py).
"""
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework_simplejwt.settings import api_settings as jwt_settings

from core.models import LoginHistory, User
from core.permissions import user_is_admin
from core.project_rules import AUTO_PROJECT

from . import daily_targets, project_work, services
from .models import MaterialChangeRequest as MCR, WorkflowEvent

DECISIONS = (WorkflowEvent.TL_APPROVED, WorkflowEvent.APPROVED, WorkflowEvent.REJECTED)


def visible_users(viewer):
    """Whose history the viewer may see. Admin: everyone. Project Manager: all teams (members and leaders).
    Team Leader: the members of the teams they lead. Always their own."""
    users = User.objects.select_related('role').order_by('username')
    if user_is_admin(viewer):
        return users
    seen = Q(team_membership__team__in=services.led_teams(viewer)) | Q(pk=viewer.pk)
    if services.is_project_manager(viewer):
        seen |= Q(team_membership__team__is_active=True) | Q(led_teams__is_active=True)
    return users.filter(seen).distinct()


def visible_events(viewer, auto=False):
    """As in Workflow History: an unsubmitted draft is private, only admins and its author see that it was saved."""
    events = services.of_project(WorkflowEvent.objects.defer('payload'), auto, 'request__')
    if user_is_admin(viewer):
        return events
    return events.exclude(Q(to_status=MCR.DRAFT) & ~Q(actor=viewer))


def _logins(auto):
    logins = LoginHistory.objects.filter(status=LoginHistory.STATUS_SUCCESS)
    return logins.filter(project_code=AUTO_PROJECT) if auto else logins


def _sessions(users, start, end, event_times, auto=False):
    """{user id: [session]} of the logins that may reach into start..end, oldest first, each with its `end`."""
    lifetime = jwt_settings.REFRESH_TOKEN_LIFETIME        # a login never lasts longer
    now = timezone.now()
    sessions = defaultdict(list)
    for s in (_logins(auto).filter(user__in=users, login_at__gte=start - lifetime, login_at__lt=end)
              .order_by('login_at', 'id')):
        sessions[s.user_id].append(s)
    for user_id, rows in sessions.items():
        for i, s in enumerate(rows):
            limit = s.login_at + lifetime
            s.is_open = s.logout_at is None and now < limit
            if s.logout_at or s.last_seen_at:
                s.end = s.logout_at or s.last_seen_at
            else:
                # logins from before last_seen_at existed: up to the last workflow action before the next login
                until = min(limit, rows[i + 1].login_at) if i + 1 < len(rows) else limit
                s.end = max((t for t in event_times[user_id] if s.login_at <= t < until), default=s.login_at)
            s.end = max(s.login_at, min(s.end, limit))
    return sessions


def _seconds(spans):
    """Total length of (start, end) spans; overlapping ones count once."""
    total, reached = 0, None
    for start, end in sorted(spans):
        if reached is None or start > reached:
            reached = start
        if end > reached:
            total += (end - reached).total_seconds()
            reached = end
    return int(total)


def rows(viewer, users, first, last, auto=False):
    """Rows of `users` for the days first..last, latest day first."""
    users = {u.id: u for u in users}
    start, end = datetime.combine(first, time.min), datetime.combine(last, time.min) + timedelta(days=1)
    targets = daily_targets.Targets(users, first, last, auto)
    with_target = daily_targets.users_with_target(users.values(), auto)

    days = defaultdict(lambda: {'spans': [], 'sessions': [], 'activities': 0, 'submitted': set(), 'decided': set()})
    event_times = defaultdict(list)
    shown = set(visible_events(viewer, auto).filter(actor__in=users, at__gte=start, at__lt=end).values_list('id', flat=True))
    for e in (services.of_project(WorkflowEvent.objects, auto, 'request__').filter(actor__in=users, at__gte=start - timedelta(days=1), at__lt=end)
              .values('id', 'actor_id', 'action', 'at', 'request_id', 'request__author_id', 'request__status',
                      'request__item_code_id')):
        event_times[e['actor_id']].append(e['at'])
        if e['at'] < start:
            continue
        if e['id'] in shown:
            days[e['actor_id'], e['at'].date()]['activities'] += 1
        # same rule as services.daily_production
        if (not auto and e['action'] == WorkflowEvent.SUBMITTED and e['request__author_id'] == e['actor_id']
                and e['request__status'] != MCR.WITHDRAWN):
            days[e['actor_id'], e['at'].date()]['submitted'].add(e['request__item_code_id'])
        elif e['action'] in DECISIONS:
            days[e['actor_id'], e['at'].date()]['decided'].add(e['request_id'])

    if auto:
        for user_id, at, pk in (project_work.generated(users, submitted_date__gte=start, submitted_date__lt=end)
                                .values_list('submitted_by', 'submitted_date', 'id')):
            days[user_id, at.date()]['submitted'].add(pk)

    for user_id, sessions in _sessions(users, start, end, event_times, auto).items():
        for s in sessions:
            day = s.login_at.date()
            while day <= s.end.date():           # a session over midnight belongs to both days
                midnight = datetime.combine(day, time.min)
                span = (max(s.login_at, midnight), min(s.end, midnight + timedelta(days=1)))
                if first <= day <= last and (span[0] < span[1] or day == s.login_at.date()):
                    days[user_id, day]['spans'].append(span)
                    days[user_id, day]['sessions'].append(s)
                day += timedelta(days=1)

    result = []
    for (user_id, day), d in days.items():
        if not d['sessions'] and not d['activities'] and not d['submitted'] and not d['decided']:
            continue                             # only drafts the viewer may not see
        user = users[user_id]
        # a stored target stays, also when the user became a Team Leader since
        has_target = targets.stored(user_id, day) or user_id in with_target
        target = targets.get(user_id, day) if has_target else None
        completed = len(d['submitted'] if has_target else d['decided'])
        latest = d['sessions'][-1] if d['sessions'] else None
        result.append({
            'user_id': user_id, 'username': user.username, 'user_name': services.display_name(user),
            'role': user.role.name if user.role else None, 'date': day,
            'login_time': d['sessions'][0].login_at if latest else None,
            'logout_time': latest.logout_at if latest else None,
            'last_active': latest.end if latest else None,
            'session_open': bool(latest and latest.is_open),
            'target': target, 'target_completed': completed >= target if has_target else None,
            'completed': completed, 'pending': max(target - completed, 0) if has_target else None,
            'working_seconds': _seconds(d['spans']), 'activities': d['activities'],
        })
    result.sort(key=lambda r: r['username'].lower())
    result.sort(key=lambda r: r['date'], reverse=True)
    return result


def activities(viewer, user, day, auto=False):
    """Logins, logouts and workflow actions of one user on one day, oldest first."""
    from .serializers import EventSerializer
    start = datetime.combine(day, time.min)
    end = start + timedelta(days=1)
    result = []
    for s in _logins(auto).filter(user=user).filter(
            Q(login_at__gte=start, login_at__lt=end) | Q(logout_at__gte=start, logout_at__lt=end)):
        for at, action in ((s.login_at, 'LOGIN'), (s.logout_at, 'LOGOUT')):
            if at and start <= at < end:
                result.append({'at': at, 'action': action, 'action_label': action.title(), 'material_code': None,
                               'subject_name': '', 'from_status': '', 'to_status': '', 'remarks': ''})
    events = (visible_events(viewer, auto).filter(actor=user, at__gte=start, at__lt=end)
              .select_related('actor', 'subject_user', 'team', 'request__project_material' if auto else 'request')
              .order_by('at', 'id'))
    times = [e.at for e in events]
    for at, e in zip(times, EventSerializer(events, many=True).data):
        result.append({**{k: e[k] for k in ('action', 'action_label', 'material_code', 'subject_name', 'from_status',
                                            'to_status', 'remarks')}, 'at': at})
    return sorted(result, key=lambda a: a['at'])
