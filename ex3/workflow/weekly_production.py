"""
Weekly Production Summary (card on My Work): the user's own production on each day of the current week, Monday to
Saturday, in the project the session has opened. Read only. Work done on a Sunday is shown in Daily Production only.

Every day has the figures of Daily Production for that date:
  completed   Project 1100: the materials submitted for the first time; Project 1101 (auto): the Material Codes generated
  target      the user's target of that day (daily_targets.py)
"""
from collections import Counter
from datetime import datetime, time, timedelta

from core.project_rules import AUTO_PROJECT

from . import daily_targets, project_work, services

CLIENT_PROJECT = '1100'
WORKING_DAYS = 6            # from Monday


def _completed(user, days, auto):
    """{day: completed count}"""
    if not auto:
        return {day: services.daily_production(user, day)[1] for day in days}
    start, end = (datetime.combine(d, time.min) for d in (days[0], days[-1] + timedelta(days=1)))
    return Counter(at.date() for at in project_work.generated(
        [user.id], submitted_date__gte=start, submitted_date__lt=end).values_list('submitted_date', flat=True))


def weekly_production(user, today, auto=False):
    monday = today - timedelta(days=today.weekday())
    week = [monday + timedelta(days=n) for n in range(WORKING_DAYS)]
    targets = daily_targets.Targets([user.pk], week[0], week[-1], auto)
    done = _completed(user, [d for d in week if d <= today], auto)
    days = []
    for day in week:
        completed, target = done.get(day, 0), targets.get(user.pk, day)
        days.append({'date': day, 'completed': completed, 'target': target, 'percent': round(completed * 100 / target)})
    return {'project_code': AUTO_PROJECT if auto else CLIENT_PROJECT, 'from': week[0], 'to': week[-1], 'today': today,
            'days': days}
