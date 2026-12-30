"""
The four analysis containers of My Work. Read only; own work only; each material code once per container.

    missing-attributes    codes the user worked on with an attribute not filled in (mandatory or optional)
    unchanged-submissions codes the user submitted exactly as received from the client
    basic-text            codes the user submitted with a Basic Text, whether they changed the client's text or not
    mandatory-pending     codes the user worked on, partly filled in, with a mandatory attribute not filled in

Each container is calculated on its own: a `base` of codes, each with one date, of which some are `listed` (the
container's count and records). The progress is the finished share of the base, so the same date rule applies to both.

Attributes follow the reports (library/report.py): the class's attribute matrix without Additional Information; no value
or a placeholder ("---", "N/A", ...) is not filled in. Values are read from the user's latest saved change.
"""
import json
from collections import Counter, defaultdict, namedtuple

from django.db import connection

from library.models import (
    ClassificationMasterAttribute, ClassificationValueAttribute, DataSourceMaster, ItemSource, ManufacturerReferenceDetails,
    ValueMaster,
)
from library.report import EXCLUDED_ATTRIBUTE_PREFIX, PLACEHOLDER_VALUES

from .assignments import class_names
from .diff import MF_FIELDS, _int, _s
from .models import MaterialChangeRequest as MCR, WorkflowEvent

MISSING, UNCHANGED, BASIC_TEXT, MANDATORY = ('missing-attributes', 'unchanged-submissions', 'basic-text',
                                             'mandatory-pending')

STATUS_LABELS = dict(MCR.STATUS_CHOICES)

Work = namedtuple('Work', 'request_id code template_id status created_at submitted_at worked_at has_text values')
# at: the date the container files the code under
Entry = namedtuple('Entry', 'code at status listed work')


# ---------------------------------------------------------------- what the user did

_WORK_SQL = r"""
    SELECT r.id, r.item_code, r.template_id, r.status, r.created_at, r.submitted_at,
           COALESCE((SELECT MAX(e.at) FROM mdm_workflow_event e
                     WHERE e.request_id = r.id AND e.actor_id = r.author_id AND e.action = ANY(%(worked)s)),
                    r.created_at),
           COALESCE(r.payload #>> '{enriched_data,basic_text}', '') ~ '\S',
           (SELECT jsonb_agg(jsonb_build_array(a->'attribute', a->'value_id', a->'value'))
            FROM jsonb_array_elements(CASE jsonb_typeof(r.payload #> '{enriched_data,attributes}')
                                      WHEN 'array' THEN r.payload #> '{enriched_data,attributes}'
                                      ELSE '[]'::jsonb END) a)::text
    FROM mdm_material_change_request r
    WHERE r.author_id = %(user)s AND r.status <> %(withdrawn)s AND r.project_material_id IS NULL
    ORDER BY r.id DESC"""


def _work(user):
    """The user's requests, latest first (withdrawn ones left out). Only the needed parts of the saved changes are
    read, in the database: a saved change is large and a user has thousands of them."""
    with connection.cursor() as cursor:
        cursor.execute(_WORK_SQL, {
            'user': user.id, 'withdrawn': MCR.WITHDRAWN,
            'worked': [WorkflowEvent.SAVED, WorkflowEvent.SUBMITTED, WorkflowEvent.RESUBMITTED]})
        rows = cursor.fetchall()
    return [Work(*r[:8], {_int(a): _int(v) or _int(v2) for a, v, v2 in json.loads(r[8] or '[]')}) for r in rows]


def _latest(work):
    """One request per material code: the latest."""
    latest = {}
    for w in work:
        latest.setdefault(w.code, w)
    return list(latest.values())


# ---------------------------------------------------------------- attributes

class _Attributes:
    """Which attributes of these requests are filled in."""

    def __init__(self, work):
        self.matrix = defaultdict(list)          # template_id -> [(attribute_id, name, mandatory)] in sequence
        for template_id, attr_id, name, mandatory in (
                ClassificationMasterAttribute.objects.filter(template__template_id__in={w.template_id for w in work})
                .exclude(attribute__attribute_value__istartswith=EXCLUDED_ATTRIBUTE_PREFIX)
                .order_by('sequence_number', 'id')
                .values_list('template__template_id', 'attribute_id', 'attribute__attribute_value', 'mandatory')):
            self.matrix[template_id].append((attr_id, name, mandatory))
        # value id -> its text if it is a placeholder, else None; an id no longer in the Value Master is no value.
        # Same rule as library.report._placeholder_value_ids, which reads the whole Value Master.
        self.values = {}
        for pk, text, abbr in ValueMaster.objects.filter(id__in={v for w in work for v in w.values.values() if v}
                                                         ).values_list('id', 'item_value_description',
                                                                       'item_value_abbreviation'):
            text, abbr = (text or '').strip(), (abbr or '').strip().upper()
            placeholder = text.upper() in PLACEHOLDER_VALUES and (not abbr or abbr in PLACEHOLDER_VALUES)
            self.values[pk] = text if placeholder or not text else None

    def total(self, w):
        return len(self.matrix[w.template_id])

    def missing(self, w, mandatory_only=False):
        return [{'attribute': name, 'mandatory': mandatory, 'value': self.values.get(w.values.get(attr_id)) or ''}
                for attr_id, name, mandatory in self.matrix[w.template_id]
                if (mandatory or not mandatory_only) and self.values.get(w.values.get(attr_id), '') is not None]


# ---------------------------------------------------------------- the four containers: user -> entries of the base

def _missing(user, work):
    work = _latest(work)
    attrs = _Attributes(work)
    return [Entry(w.code, w.worked_at, w.status, bool(attrs.missing(w)), w) for w in work if attrs.total(w)]


def _mandatory(user, work):
    work = _latest(work)
    attrs = _Attributes(work)
    return [Entry(w.code, w.worked_at, w.status, bool(attrs.missing(w, mandatory_only=True)), w) for w in work
            if len(attrs.missing(w)) < attrs.total(w)          # something is filled in
            and any(mandatory for _, _, mandatory in attrs.matrix[w.template_id])]


def _basic_text(user, work):
    # the latest submitted request of a code, else its latest draft. submitted_at stays when a returned request is saved
    # as draft again, so a code once submitted is not lost from the count while it is corrected
    work = [w for w in work if w.has_text]
    chosen = {w.code: w for w in _latest(work)} | {w.code: w for w in _latest([w for w in work if w.submitted_at])}
    return [Entry(w.code, w.submitted_at or w.worked_at, w.status, bool(w.submitted_at), w) for w in chosen.values()]


# the last submission of each material code, with what was sent then (the request itself may be a newer draft).
# same: class, header fields and texts are the client's (line endings and outer spaces are not a change)
_SUBMISSIONS_SQL = r"""
    SELECT x.request_id, x.item_code, x.at, x.template_id,
           (s.classification_template_id = x.template_id
            OR EXISTS (SELECT 1 FROM mdm_classification_value c
                       WHERE c.item_code = x.item_code AND c.template_id = x.template_id))
           AND d->>'uom' = s.uom_id::text AND d->>'discipline' = s.discipline_id::text
           AND d->>'material_group' = s.material_group_id::text
           AND NOT EXISTS (
               SELECT 1 FROM (VALUES (d->>'short_desc', s.short_desc), (d->>'company_code', s.company_code),
                                     (d->>'po_text', s.po_text), (d->>'basic_text', s.basic_text),
                                     (d->>'inspection_text', s.inspection_text),
                                     (d->>'internal_comments', s.internal_comments)) f(sent, client)
               WHERE btrim(replace(COALESCE(f.sent, ''), chr(13), ''), E' \n\t')
                  <> btrim(replace(COALESCE(f.client, ''), chr(13), ''), E' \n\t')),
           (SELECT jsonb_agg(jsonb_build_array(a->'attribute', a->'value_id', a->'value', a->'dataURL', a->'datasource'))
            FROM jsonb_array_elements(CASE jsonb_typeof(d->'attributes') WHEN 'array' THEN d->'attributes'
                                      ELSE '[]'::jsonb END) a)::text,
           (x.payload->'enriched_mf_data')::text
    FROM (SELECT DISTINCT ON (r.item_code) e.request_id, r.item_code, r.template_id, e.at,
                 COALESCE(e.payload, r.payload) AS payload
          FROM mdm_material_change_request r JOIN mdm_workflow_event e ON e.request_id = r.id
          WHERE r.author_id = %(user)s AND r.status <> %(withdrawn)s AND r.project_material_id IS NULL AND e.action = ANY(%(submitted)s)
          ORDER BY r.item_code, e.at DESC, e.id DESC) x
    JOIN mdm_item_source s ON s.material_code = x.item_code
    CROSS JOIN LATERAL (SELECT x.payload->'enriched_data' AS d) p"""


def _manufacturer_rows(rows):
    """Comparable content of manufacturer reference rows (dicts), in any order."""
    return Counter((_int(r.get('manufacturer')), _s(r.get('manufacturer_part_number')),
                    *(_s(r.get(field)) for field, _ in MF_FIELDS)) for r in rows)


def _unchanged(user, work):
    """Base: the codes the user submitted. Listed: those whose last submission is the client's data as received, in the
    header fields, texts, attributes (values, sources) and manufacturer references. The editor itself sets the source
    "Existing Data" on the client's values: that is not a change by the user."""
    with connection.cursor() as cursor:
        cursor.execute(_SUBMISSIONS_SQL, {'user': user.id, 'withdrawn': MCR.WITHDRAWN,
                                          'submitted': [WorkflowEvent.SUBMITTED, WorkflowEvent.RESUBMITTED]})
        rows = cursor.fetchall()
    same = [r[1] for r in rows if r[4]]                # only these need the attributes and references of the client
    values, manufacturers = defaultdict(dict), defaultdict(list)
    for code, template_id, attr_id, value_id in ClassificationValueAttribute.objects.filter(
            template__item_code__in=same, value__isnull=False).values_list(
            'template__item_code_id', 'template__template_id', 'attribute_id', 'value_id'):
        values[code, template_id][attr_id] = value_id
    for r in ManufacturerReferenceDetails.objects.filter(material_number__in=same).values(
            'material_number_id', 'manufacturer', 'manufacturer_part_number', *(field for field, _ in MF_FIELDS)):
        manufacturers[r['material_number_id']].append(r)
    existing_data = set(DataSourceMaster.objects.filter(dataSource_value__iexact='Existing Data')
                        .values_list('id', flat=True))

    def unchanged(code, template_id, attributes, references):
        sent = {}
        for attr, value_id, value, url, source in json.loads(attributes or '[]'):
            if _s(url) or (_int(source) and _int(source) not in existing_data):
                return False                           # a source the user entered
            value_id = _int(value_id) or _int(value)
            if value_id:
                sent[_int(attr)] = value_id
        references = [r for r in json.loads(references or 'null') or [] if isinstance(r, dict)]
        return (sent == values.get((code, template_id), {})
                and _manufacturer_rows(references) == _manufacturer_rows(manufacturers.get(code, [])))

    requests = {w.request_id: w for w in work}
    return [Entry(code, at, requests[pk].status, bool(header_same and unchanged(code, template_id, attrs, refs)),
                  requests[pk]) for pk, code, at, template_id, header_same, attrs, refs in rows if pk in requests]


CATEGORIES = {MISSING: _missing, UNCHANGED: _unchanged, BASIC_TEXT: _basic_text, MANDATORY: _mandatory}


# ---------------------------------------------------------------- figures and records

def _figures(category, entries):
    """count: the container's records; done of base: its progress."""
    base, count = len(entries), sum(e.listed for e in entries)
    return {'count': count, 'base': base, 'done': count if category in (UNCHANGED, BASIC_TEXT) else base - count}


def summary(user):
    """{category: {count, base, done}} for the My Work cards."""
    work = _work(user)
    return {category: _figures(category, entries(user, work)) for category, entries in CATEGORIES.items()}


def analysis(user, category, day=None, status='', page=1, page_size=25):
    """One container: figures (of one day, or all dates), figures per date (always all dates) and a page of records."""
    return page_of(category, CATEGORIES[category](user, _work(user)), _records, day, status, page, page_size)


def page_of(category, entries, records, day=None, status='', page=1, page_size=25):
    """analysis() of these entries; records(category, entries) makes their rows. Also for Project 1101 (project_work.py)."""
    per_day = defaultdict(list)
    for e in entries:
        per_day[e.at.date()].append(e)
    if day:
        entries = per_day.get(day, [])
    listed = [e for e in entries if e.listed]
    by_status = Counter(e.status for e in listed)
    rows = sorted((e for e in listed if not status or e.status == status), key=lambda e: e.code)
    rows.sort(key=lambda e: e.at, reverse=True)
    return {
        'category': category, 'date': day, **_figures(category, entries),
        'by_status': [{'status': s, 'status_label': label, 'count': by_status[s]}
                      for s, label in STATUS_LABELS.items() if by_status[s]],
        'by_date': [{'date': d, **_figures(category, per_day[d])} for d in sorted(per_day, reverse=True)],
        'total': len(rows), 'page': page, 'page_size': page_size,
        'results': records(category, rows[(page - 1) * page_size: page * page_size]),
    }


def _records(category, entries):
    requests = {r['id']: r for r in MCR.objects.filter(id__in=[e.work.request_id for e in entries]).values(
        'id', 'payload__enriched_data__short_desc', 'payload__enriched_data__basic_text')}
    materials = {m['material_code']: m for m in ItemSource.objects.filter(material_code__in=[e.code for e in entries])
                 .values('material_code', 'short_desc')}
    names = class_names({e.work.template_id for e in entries})
    attrs = _Attributes([e.work for e in entries]) if category in (MISSING, MANDATORY) else None
    rows = []
    for e in entries:
        request = requests.get(e.work.request_id, {})
        # an unchanged submission has the client's description; its request may hold a newer, corrected draft
        proposed = '' if category == UNCHANGED else request.get('payload__enriched_data__short_desc')
        row = {
            'material_code': e.code,
            'material_name': str(proposed or '').strip() or materials[e.code]['short_desc'] or '',
            'class_name': names.get(e.work.template_id, ''),
            'date': e.at, 'status': e.status, 'status_label': STATUS_LABELS[e.status],
        }
        if attrs:
            row['missing'] = attrs.missing(e.work, mandatory_only=category == MANDATORY)
            row['attributes'] = attrs.total(e.work)
            row['filled'] = row['attributes'] - len(attrs.missing(e.work))
        if category == BASIC_TEXT:
            row['basic_text'] = request.get('payload__enriched_data__basic_text') or ''
        rows.append(row)
    return rows
