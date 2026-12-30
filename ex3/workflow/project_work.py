"""
My Work of Project 1101 (Material Code Generation): the containers of Project 1100's My Work, counted from the project's
own materials and their approval requests (project_materials.py). Read only; the answers have the format of the
Project 1100 ones (services.py, work_analysis.py), so the same pages show them.

A user's own materials: the drafts they began and the materials they submitted. Its stage is that of the user's own
latest request, so a change another user submits later does not move it.
"""
from itertools import groupby

from django.db.models import Case, Count, F, Q, Subquery, OuterRef, Value, When
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from core.project_rules import AUTO_PROJECT
from library.models import ProjectMaterial
from library.report import EXCLUDED_ATTRIBUTE_PREFIX, PLACEHOLDER_VALUES
from library.services.class_master import class_attributes

from . import daily_targets
from .models import MaterialChangeRequest as MCR, WorkflowEvent
from .work_analysis import BASIC_TEXT, MANDATORY, MISSING, STATUS_LABELS, UNCHANGED, Entry, _figures, page_of

SENT = (WorkflowEvent.SUBMITTED, WorkflowEvent.RESUBMITTED)


def materials(user=None):
    """Every material (user: the user's own ones) with its stage, its latest request and when that was submitted."""
    latest = MCR.objects.filter(project_material=OuterRef('pk')).order_by('-id')
    if user:
        latest = latest.filter(author=user)
    qs = ProjectMaterial.objects.filter(project_code=AUTO_PROJECT, deleted_date__isnull=True).select_related(
        'class_master__noun', 'class_master__modifier1', 'class_master__modifier2', 'class_master__modifier3',
        'discipline').annotate(
        last_request=Subquery(latest.values('id')[:1]),
        stage=Coalesce(Subquery(latest.values('status')[:1]),
                       Case(When(material_code__isnull=True, then=Value(MCR.DRAFT)), default=Value(MCR.SUBMITTED))),
        sent_at=Coalesce(Subquery(latest.values('submitted_at')[:1]), F('submitted_date')),
        returned_at=Subquery(latest.values('decided_at')[:1]))
    if user:
        qs = qs.filter(Q(material_code__isnull=True, created_by=user.id) | Q(submitted_by=user.id)
                       | Q(last_request__isnull=False))
    return qs


def summary(user):
    """Counts of the My Work cards and My Status."""
    counts = materials(user).aggregate(
        drafts=Count('id', filter=Q(stage=MCR.DRAFT)),
        submitted=Count('id', filter=Q(stage__in=(MCR.SUBMITTED, MCR.PENDING_PM))),
        returned=Count('id', filter=Q(stage=MCR.REJECTED)),
        completed=Count('id', filter=Q(stage=MCR.APPROVED)))
    counts['deleted'] = ProjectMaterial.objects.filter(
        project_code=AUTO_PROJECT, deleted_date__isnull=False, created_by=user.id).count()
    return {**counts, 'total': sum(counts.values()), 'materials': materials().count()}


# ---------------------------------------------------------------- Daily Production

def generated(user_ids, **dates):
    """Materials counted as completed work: once each, on the day the user generated the Material Code."""
    return ProjectMaterial.objects.filter(project_code=AUTO_PROJECT, submitted_by__in=user_ids, **dates)


def daily_production(user, day):
    """The user's work of one day against the daily target, and the Material Codes generated on every day."""
    worked = {}
    own = ProjectMaterial.objects.filter(project_code=AUTO_PROJECT, deleted_date__isnull=True)
    for rows in (
            own.filter(created_by=user.id, created_date__date=day).values_list('id', 'created_date'),
            own.filter(modified_by=user.id, modified_date__date=day).values_list('id', 'modified_date'),
            own.filter(submitted_by=user.id, submitted_date__date=day).values_list('id', 'submitted_date'),
            WorkflowEvent.objects.filter(actor=user, action__in=SENT, at__date=day, request__project_material__in=own)
            .values_list('request__project_material_id', 'at')):
        for pk, at in rows:
            worked[pk] = max(at, worked.get(pk, at))
    results = sorted(({
        'id': m.id, 'material_code': m.material_code, 'material_name': m.short_desc,
        'class_name': m.class_master.shown_name, 'worked_at': worked[m.id], 'status': m.stage,
        'status_label': STATUS_LABELS[m.stage]} for m in materials().filter(id__in=worked)),
        key=lambda r: r['worked_at'], reverse=True)
    days = (generated([user.id]).annotate(day=TruncDate('submitted_date')).values('day').annotate(count=Count('id'))
            .order_by('-day').values('day', 'count'))
    completed = generated([user.id], submitted_date__date=day).count()
    target = daily_targets.target_for(user, day, auto=True)
    return {'date': day, 'today': timezone.now().date(), 'target': target, 'worked': len(results), 'completed': completed,
            'percent': round(completed * 100 / target), 'results': results, 'days': list(days)}


# ---------------------------------------------------------------- Production Analysis

class _Attributes:
    """Which attributes of the material's class are filled in; the same rules as in Project 1100."""

    def __init__(self):
        self._classes = {}

    def of(self, m):
        if m.class_master_id not in self._classes:
            self._classes[m.class_master_id] = [
                a for a in class_attributes(m.class_master)
                if not a['attribute_name'].upper().startswith(EXCLUDED_ATTRIBUTE_PREFIX)]
        return self._classes[m.class_master_id]

    def missing(self, m, mandatory_only=False):
        texts = {a.attribute_id: a.value_text.strip() for a in m.attributes.all()}
        return [{'attribute': a['attribute_name'], 'mandatory': a['mandatory'], 'value': texts.get(a['attribute'], '')}
                for a in self.of(m) if (a['mandatory'] or not mandatory_only)
                and texts.get(a['attribute'], '').upper() in ('', *PLACEHOLDER_VALUES)]


def _entry(m, at, listed):
    return Entry(m.material_code or '–', at, m.stage, bool(listed), m)


def _missing(user, attrs):
    return [_entry(m, m.modified_date, attrs.missing(m))
            for m in materials(user).prefetch_related('attributes') if attrs.of(m)]


def _mandatory(user, attrs):
    return [_entry(m, m.modified_date, attrs.missing(m, mandatory_only=True))
            for m in materials(user).prefetch_related('attributes')
            if len(attrs.missing(m)) < len(attrs.of(m)) and any(a['mandatory'] for a in attrs.of(m))]


def _basic_text(user, attrs):
    return [_entry(m, m.sent_at or m.modified_date, m.material_code)
            for m in materials(user).filter(basic_text__regex=r'\S')]


def _unchanged(user, attrs):
    """No client data in this project: compared is what was submitted before. Base: the materials whose last submission
    is the user's and not the first one; listed: those sent again without any change."""
    own = {m.id: m for m in materials(user)}
    events = (WorkflowEvent.objects.filter(action__in=SENT, request__project_material__in=own).order_by(
        'request__project_material_id', 'id').values_list('request__project_material_id', 'actor_id', 'at', 'payload'))
    entries = []
    for pk, sent in groupby(events, key=lambda e: e[0]):
        *_, before, last = [None, *sent]
        if before and last[1] == user.id:
            entries.append(_entry(own[pk], last[2], before[3] and before[3] == last[3]))
    return entries


CATEGORIES = {MISSING: _missing, UNCHANGED: _unchanged, BASIC_TEXT: _basic_text, MANDATORY: _mandatory}


def analysis_summary(user):
    attrs = _Attributes()
    return {category: _figures(category, entries(user, attrs)) for category, entries in CATEGORIES.items()}


def analysis(user, category, *choice):
    attrs = _Attributes()

    def records(category, entries):
        rows = []
        for e in entries:
            m = e.work
            row = {'material_code': e.code, 'material_name': m.short_desc, 'class_name': m.class_master.shown_name,
                   'date': e.at, 'status': e.status, 'status_label': STATUS_LABELS[e.status]}
            if category in (MISSING, MANDATORY):
                row['missing'] = attrs.missing(m, mandatory_only=category == MANDATORY)
                row['attributes'] = len(attrs.of(m))
                row['filled'] = row['attributes'] - len(attrs.missing(m))
            if category == BASIC_TEXT:
                row['basic_text'] = m.basic_text
            rows.append(row)
        return rows
    return page_of(category, CATEGORIES[category](user, attrs), records, *choice)
