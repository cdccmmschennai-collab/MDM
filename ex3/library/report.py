"""
Report screen (3 reports + their Excel exports):
  1. Mandatory Field Completion: an item is listed when at least one mandatory attribute of its
     template is not filled in: no attribute row, no value, or a placeholder value. Mandatory
     attributes come from the existing configuration: ClassificationMasterAttribute.mandatory.
  2. Class Attribute Completion: all attributes of the template's attribute matrix.
  3. Placeholder Detection: attribute values that are placeholders (PLACEHOLDER_VALUES).
Additional Information attributes are excluded from all three reports.

Values are read the way Material Enrichment shows them: the Enriched record (ItemMaster) when the item
has one, otherwise the Existing record (ClassificationValue); items with neither have no values.
Read-only: nothing here writes to the database.
"""
import functools
import gzip
import logging
import os
import pickle
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone
from django.db.models import F, Q
from django.db.models.functions import Trim, Upper

from .models import (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue,
    ClassificationValueAttribute, DisciplineMaster, ItemMaster, ItemMasterAttribute,
    ItemMasterManufacturerReference, ItemSource, ManufacturerDetails, ManufacturerReferenceDetails,
    ModifierMaster, NounMaster, ValueMaster,
)

# Values that are placeholders, not real values (compared trimmed, case-insensitive)
PLACEHOLDER_VALUES = ['---', 'NA', 'N/A', 'TBD', '.', '0', 'NIL', 'UNKNOWN']
# Attributes left out of all three reports (name starts with this, e.g. ADDITIONAL INFORMATION-1)
EXCLUDED_ATTRIBUTE_PREFIX = 'ADDITIONAL INFORMATION'

ENRICHED, EXISTING, NONE = 'Enriched', 'Existing', 'Not classified'

logger = logging.getLogger(__name__)

# Building a report reads every attribute row (millions on large databases), while the screen asks for
# it again on every page change / tab switch. So each built report is kept in memory:
#   - for REPORT_CACHE_SECONDS it is returned as it is;
#   - after that it is returned only if its tables have not changed since it was built;
#   - build_x(refresh=True) (the Refresh button) always rebuilds it from the database.
# One build at a time per report: concurrent requests wait for that build instead of starting more.
REPORT_CACHE_SECONDS = 15 * 60


def _data_version(models):
    """
    Changes whenever rows of these tables are added, updated or deleted: PostgreSQL's own change
    counters (about 10 ms; the tables are not read). None = unknown, so nothing may be reused.
    PostgreSQL can publish a change a few seconds late, hence Refresh never relies on this.
    """
    if connection.vendor != 'postgresql':
        return None
    tables = sorted({m._meta.db_table for m in models})
    with connection.cursor() as cursor:
        # filenode: TRUNCATE is not counted, but gives the table a new file;
        # server start: the counters can restart from 0 after a crash
        cursor.execute("""
            SELECT relid, n_tup_ins, n_tup_upd, n_tup_del, pg_relation_filenode(relid), pg_postmaster_start_time()
            FROM pg_stat_user_tables
            WHERE relid = ANY(SELECT to_regclass(quote_ident(t)) FROM unnest(%s::text[]) t)
              AND current_setting('track_counts') = 'on'
            ORDER BY relid""", [tables])
        version = cursor.fetchall()
    return version if len(version) == len(tables) else None


def _cached_report(*models):
    """Keep the built report in memory (see REPORT_CACHE_SECONDS). models: every table it reads."""
    def decorate(func):
        lock = threading.Lock()
        state = {'data': None, 'built_at': 0.0, 'version': None, 'generated_at': None, 'published_at': None}

        def reusable(refresh, requested_at):
            if state['data'] is None:
                return False
            if refresh:
                # a refresh that waited for another build started after it asked: use that build
                return state['built_at'] >= requested_at
            return (time.monotonic() - state['built_at'] < REPORT_CACHE_SECONDS
                    or (state['version'] is not None and state['version'] == _data_version(models)))

        def build(refresh=False, publish=False):
            """(data, generated_at); publish: also save this build as the shared report (once per build)."""
            requested_at = time.monotonic()
            with lock:
                if not reusable(refresh, requested_at):
                    version = _data_version(models)  # before reading: a change during the build is noticed later
                    state.update(data=func(refresh), built_at=time.monotonic(), version=version,
                                 generated_at=timezone.now())
                data, generated_at, built_at = state['data'], state['generated_at'], state['built_at']
                to_publish = publish and state['published_at'] != built_at
                if to_publish:
                    state['published_at'] = built_at
            if to_publish:   # outside the lock: other requests for this report do not wait for the file
                try:
                    publish_report(wrapper.__name__, data, generated_at)
                except Exception:
                    logger.exception('Could not publish report %s', wrapper.__name__)
                    with lock:
                        if state['published_at'] == built_at:
                            state['published_at'] = None   # try again on the next Admin request
            return data, generated_at

        @functools.wraps(func)
        def wrapper(refresh=False):
            return build(refresh)[0]
        wrapper.build = build
        return wrapper
    return decorate


# ---------- Shared (published) report ----------
# The Admin's build of each report is saved as a file (MEDIA_ROOT/report_snapshots/<builder>.pkl.gz): every
# other user is served that copy, so they see exactly the Admin's report straight away, without a rebuild.
# A file is shared by all server processes and survives a restart. Only this module writes these files.
SNAPSHOT_FOLDER = 'report_snapshots'
_snapshot_memory = {}   # path -> ((mtime_ns, size), data, generated_at): read each file once per process
_snapshot_locks = defaultdict(threading.Lock)
_snapshot_locks_guard = threading.Lock()


def _snapshot_path(name):
    return Path(settings.MEDIA_ROOT) / SNAPSHOT_FOLDER / f'{name}.pkl.gz'


def _snapshot_lock(path):
    with _snapshot_locks_guard:
        return _snapshot_locks[str(path)]


def publish_report(name, data, generated_at):
    """Save a built report as the shared copy (temporary file + rename: readers never see half a file)."""
    path = _snapshot_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', compresslevel=1) as f:
            pickle.dump({'generated_at': generated_at, 'data': data}, f, protocol=pickle.HIGHEST_PROTOCOL)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:   # Windows: a reader still has the old file open
                if attempt == 4:
                    raise
                time.sleep(0.2)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    st = path.stat()
    with _snapshot_lock(path):
        _snapshot_memory[str(path)] = ((st.st_mtime_ns, st.st_size), data, generated_at)


def load_published(name):
    """(data, generated_at) of the shared copy, or None when the Admin has not generated it yet."""
    path = _snapshot_path(name)
    try:
        st = path.stat()
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    with _snapshot_lock(path):
        hit = _snapshot_memory.get(str(path))
        if hit and hit[0] == key:
            return hit[1], hit[2]
        try:
            with gzip.open(path, 'rb') as f:
                saved = pickle.load(f)
        except Exception:
            logger.exception('Could not read published report %s', name)
            return None
        _snapshot_memory[str(path)] = (key, saved['data'], saved['generated_at'])
        return saved['data'], saved['generated_at']


def get_report(builder, user, refresh=False):
    """
    The report a user sees: (data, generated_at, can_refresh).
    Admin: built as before (refresh = rebuild from the database) and published for everyone.
    Others: the Admin's published copy, never rebuilt (refresh is ignored); before the Admin has generated it,
    the kept report as before.
    """
    from core.permissions import user_is_admin
    if user_is_admin(user):
        data, generated_at = builder.build(refresh, publish=True)
        return data, generated_at, True
    published = load_published(builder.__name__)
    if published is None:
        published = builder.build(False)
    return published[0], published[1], False


def _shared_part(*models):
    """
    Keep the last result of a slow step that several reports need, for as long as its tables and its
    arguments stay the same. These steps read only the client's original data, so saving enriched
    materials does not repeat them. The result is shared: callers must not modify it.
    """
    def decorate(func):
        lock = threading.Lock()
        state = {'data': None, 'args': None, 'version': None}

        @functools.wraps(func)
        def wrapper(*args, refresh=False):
            with lock:
                version = _data_version(models)
                if refresh or version is None or version != state['version'] or args != state['args']:
                    state.update(data=func(*args), args=args, version=version)
                return state['data']
        return wrapper
    return decorate


def _placeholder_value_ids():
    """
    Value Master ids that are placeholders: the description is a placeholder AND the abbreviation
    is empty or a placeholder too (so e.g. 'NA' with abbreviation 'SODIUM' is a real value).
    """
    qs = (ValueMaster.objects
          .annotate(_desc=Upper(Trim('item_value_description')), _abbr=Upper(Trim('item_value_abbreviation')))
          .filter(_desc__in=PLACEHOLDER_VALUES)
          .filter(Q(_abbr__in=PLACEHOLDER_VALUES) | Q(_abbr='') | Q(item_value_abbreviation__isnull=True)))
    return set(qs.values_list('id', flat=True))


def _excluded_attribute_ids():
    return set(AttributeMaster.objects.filter(attribute_value__istartswith=EXCLUDED_ATTRIBUTE_PREFIX)
               .values_list('id', flat=True))


def _mandatory_config():
    """{template_id: {attribute_id, ...}} from Classification Master (Additional Information excluded)."""
    excluded = _excluded_attribute_ids()
    mand = defaultdict(set)
    for template_id, attribute_id in (ClassificationMasterAttribute.objects.filter(mandatory=True)
                                      .exclude(attribute_id__in=excluded)
                                      .values_list('template__template_id', 'attribute_id')):
        mand[template_id].add(attribute_id)
    return mand


@_shared_part(ItemSource, ClassificationValue, DisciplineMaster)
def _source_items():
    """({material_code: basis} without the Enriched records, {material_code: discipline})."""
    basis, discipline_of = {}, {}
    for code, template_id, discipline in ItemSource.objects.values_list(
            'material_code', 'classification_template_id', 'discipline__discipline'):
        discipline_of[code] = discipline
        if template_id is not None:
            basis[code] = (NONE, None, template_id)
    for rec_id, code, template_id in (ClassificationValue.objects.order_by('id')
                                      .values_list('id', 'item_code_id', 'template_id')):
        basis[code] = (EXISTING, rec_id, template_id)
    return basis, discipline_of


def _item_basis(refresh=False):
    """
    ({material_code: (basis, record_id, template_id)}: Enriched > Existing > not classified,
     {material_code: discipline}).
    """
    source_basis, discipline_of = _source_items(refresh=refresh)
    basis = dict(source_basis)
    for rec_id, code, template_id in (ItemMaster.objects.order_by('id')
                                      .values_list('id', 'item_code_id', 'template_id')):
        basis[code] = (ENRICHED, rec_id, template_id)
    return basis, discipline_of


NO_COUNTS = (0, 0, 0, 0)


def _count_values(model, placeholders, excluded):
    """
    {record_id: (checked, filled, mandatory_checked, mandatory_filled)}, counted by PostgreSQL over the
    attributes of the record's attribute matrix (Additional Information excluded). An attribute is
    checked when it has a value and filled when it has a real one (not a placeholder).
    """
    record = model._meta.get_field('template').related_model
    with connection.cursor() as cursor:
        cursor.execute(f"""
            SELECT a.template_id,
                   COUNT(DISTINCT a.attribute_id),
                   COUNT(DISTINCT a.attribute_id) FILTER (WHERE a.value_id <> ALL(%(placeholders)s::bigint[])),
                   COUNT(DISTINCT a.attribute_id) FILTER (WHERE m.mandatory),
                   COUNT(DISTINCT a.attribute_id) FILTER (WHERE m.mandatory
                                                          AND a.value_id <> ALL(%(placeholders)s::bigint[]))
            FROM {model._meta.db_table} a
            JOIN {record._meta.db_table} r ON r.id = a.template_id
            JOIN {ClassificationMaster._meta.db_table} c ON c.template_id = r.template_id
            JOIN {ClassificationMasterAttribute._meta.db_table} m
              ON m.template_id = c.id AND m.attribute_id = a.attribute_id
            WHERE a.value_id IS NOT NULL AND a.attribute_id <> ALL(%(excluded)s::bigint[])
            GROUP BY a.template_id""", {'placeholders': list(placeholders), 'excluded': list(excluded)})
        return {row[0]: row[1:] for row in cursor.fetchall()}


def _existing_record_templates():
    """Changes when an Existing record is added, deleted or moved to another template (about 0.3 s)."""
    with connection.cursor() as cursor:
        cursor.execute(f"""
            SELECT COUNT(*), SUM(hashtextextended(id || ':' || template_id, 0))
            FROM {ClassificationValue._meta.db_table}""")
        return cursor.fetchone()


# ClassificationValue is not listed: completing a material changes its isCompleted flag, which has no
# effect on the counts. What does (the records' templates) is passed as record_templates.
@_shared_part(ClassificationValueAttribute, ClassificationMaster, ClassificationMasterAttribute)
def _existing_counts(placeholders, excluded, record_templates):
    return _count_values(ClassificationValueAttribute, placeholders, excluded)


def _matrix_counts(placeholders, refresh=False):
    """{basis: {record_id: counts}} of every record, see _count_values."""
    excluded = _excluded_attribute_ids()
    return {EXISTING: _existing_counts(placeholders, excluded, _existing_record_templates(), refresh=refresh),
            ENRICHED: _count_values(ItemMasterAttribute, placeholders, excluded),
            NONE: {}}


# Tables the three attribute matrix reports read
MATRIX_REPORT_TABLES = (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue,
    ClassificationValueAttribute, DisciplineMaster, ItemMaster, ItemMasterAttribute, ItemSource, ValueMaster)


@_cached_report(*MATRIX_REPORT_TABLES)
def build_incomplete_report(refresh=False):
    """Incomplete items (sorted by material code) and the Discipline-wise summary."""
    mand = _mandatory_config()
    placeholders = _placeholder_value_ids()
    basis, discipline_of = _item_basis(refresh)
    counts = _matrix_counts(placeholders, refresh)

    items = []
    # per discipline over ALL items that have mandatory attributes (complete ones too):
    # items = incomplete items; mandatory_required - mandatory_completed = incomplete_fields
    keys = ('total_items', 'items', 'mandatory_required', 'mandatory_completed', 'incomplete_fields')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    for code, (kind, rec_id, template_id) in basis.items():
        required = mand.get(template_id)
        if not required:
            continue
        missing = len(required) - counts[kind].get(rec_id, NO_COUNTS)[3]
        disc = discipline_of.get(code) or ''
        d = by_disc[disc]
        d['total_items'] += 1
        d['mandatory_required'] += len(required)
        d['mandatory_completed'] += len(required) - missing
        if missing:
            d['items'] += 1
            d['incomplete_fields'] += missing
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'missing_count': missing,
                          'mandatory_required': len(required),
                          'mandatory_completed': len(required) - missing,
                          'discipline': disc})
    items.sort(key=lambda i: i['material_code'])

    summary = [{'discipline': d, **v, 'complete_items': v['total_items'] - v['items']}
               for d, v in sorted(by_disc.items())]
    total = {'discipline': 'Total', **{k: sum(s[k] for s in summary) for k in keys + ('complete_items',)}}
    return {'items': items, 'summary': summary, 'total': total,
            'mandatory': mand, 'placeholders': placeholders}


COUNT_KEYS = ('missing_count', 'mandatory_required', 'mandatory_completed',  # Mandatory report
              'required', 'completed', 'incomplete',                      # Class Attribute report
              'checked', 'valid', 'placeholders', 'mandatory_placeholders',  # Placeholder Detection
              'values', 'with_source', 'without_source',                  # Source Gap Report
              'row_key', 'group_id', 'group_size', 'manufacturer', 'part_number', 'attribute_values',  # Part Number Duplicate
              'attribute_text')                                           # Attribute Duplicate


def item_details(codes):
    """{material_code: item fields shown in the report tables}."""
    return {
        r['material_code']: r for r in ItemSource.objects.filter(material_code__in=codes).values(
            'material_code', 'short_desc', 'company_code', uom_code=F('uom__uom_code'),
            discipline_name=F('discipline__discipline'), material_group_desc=F('material_group__material_desc'))
    }


def report_rows(items, mand, placeholders, missing_scope='mandatory'):
    """
    Item details + every Item Source Value (Seq, Attribute, Value, Data Source, URL) for items
    (Additional Information attributes excluded).
    missing_scope 'mandatory': only unfilled mandatory attributes are flagged missing (Mandatory report);
    'all': every unfilled attribute is flagged missing (Class Attribute report);
    'placeholder': attributes holding a placeholder value are flagged (Placeholder Detection);
    'source': attributes with a real value but no Data Source and no URL are flagged (Source Gap Report).
    """
    excluded = _excluded_attribute_ids()
    codes = [i['material_code'] for i in items]
    details = item_details(codes)

    attrs = defaultdict(list)
    enriched_ids = [i['record_id'] for i in items if i['basis'] == ENRICHED]
    for a in (ItemMasterAttribute.objects.filter(template_id__in=enriched_ids)
              .select_related('attribute', 'value', 'datasource')):
        attrs[(ENRICHED, a.template_id)].append(
            (a.sequence_number, a.attribute_id, a.attribute.attribute_value, a.value,
             a.datasource.dataSource_value if a.datasource else '', a.dataURL or ''))
    existing_ids = [i['record_id'] for i in items if i['basis'] == EXISTING]
    for a in (ClassificationValueAttribute.objects.filter(template_id__in=existing_ids)
              .select_related('attribute', 'value')):
        attrs[(EXISTING, a.template_id)].append(
            (a.sequence_number, a.attribute_id, a.attribute.attribute_value, a.value, '', ''))
    # Not classified: the template's attributes with no values (as Item Master shows them)
    templates = {i['template_id'] for i in items if i['basis'] == NONE}
    template_attrs = defaultdict(list)
    for a in (ClassificationMasterAttribute.objects.filter(template__template_id__in=templates)
              .select_related('attribute', 'template')):
        template_attrs[a.template.template_id].append(
            (a.sequence_number, a.attribute_id, a.attribute.attribute_value, None, '', ''))

    rows = []
    for i in items:
        d = details.get(i['material_code'], {})
        source = (template_attrs[i['template_id']] if i['basis'] == NONE
                  else attrs[(i['basis'], i['record_id'])])
        required = mand.get(i['template_id'], set())
        attributes = []
        for seq, attr_id, name, value, data_source, url in sorted(source, key=lambda x: x[0]):
            if attr_id in excluded:
                continue
            is_mandatory = attr_id in required
            is_placeholder = value is not None and value.id in placeholders
            unfilled = value is None or is_placeholder
            if missing_scope == 'all':
                flagged = unfilled
            elif missing_scope == 'placeholder':
                flagged = is_placeholder
            elif missing_scope == 'source':
                flagged = not unfilled and not data_source and not url.strip()
            elif missing_scope == 'duplicate':
                flagged = False  # Exact Duplicate: nothing to flag
            else:
                flagged = is_mandatory and unfilled
            attributes.append({
                'sequence_number': seq,
                'attribute': name,
                'value': value.item_value_description if value else '',
                'data_source': data_source,
                'url': url,
                'mandatory': is_mandatory,
                'placeholder': is_placeholder,
                'missing': flagged,
            })
        rows.append({
            'material_code': i['material_code'],
            'short_desc': d.get('short_desc') or '',
            'uom_code': d.get('uom_code') or '',
            'discipline': d.get('discipline_name') or '',
            'material_group': d.get('material_group_desc') or '',
            'template_id': i['template_id'],
            'company_code': d.get('company_code') or '',
            'basis': i['basis'],
            **{k: i[k] for k in COUNT_KEYS if k in i},
            'attributes': attributes,
        })
    return rows


def _pct(part, whole):
    return round(part * 100.0 / whole, 1) if whole else None


def _matrix_config():
    """({template_id: {all attribute ids}}, {template_id: {mandatory ids}}), Additional Information excluded."""
    excluded = _excluded_attribute_ids()
    attrs_by_t, mand_by_t = defaultdict(set), defaultdict(set)
    for template_id, attr_id, mandatory in (ClassificationMasterAttribute.objects
                                            .exclude(attribute_id__in=excluded)
                                            .values_list('template__template_id', 'attribute_id', 'mandatory')):
        attrs_by_t[template_id].add(attr_id)
        if mandatory:
            mand_by_t[template_id].add(attr_id)
    return attrs_by_t, mand_by_t


@_cached_report(*MATRIX_REPORT_TABLES, NounMaster, ModifierMaster)
def build_class_completion(refresh=False):
    """
    Class Attribute Completion: per classification, all attributes of its Attribute Matrix
    (Classification Master attributes: mandatory and non-mandatory; Additional Information excluded)
    required vs filled vs remaining, over every item of that classification (same basis rules).
    """
    placeholders = _placeholder_value_ids()
    basis, discipline_of = _item_basis(refresh)
    attrs_by_t, mand_by_t = _matrix_config()
    counts = _matrix_counts(placeholders, refresh)

    per = defaultdict(lambda: {'items': 0, 'required': 0, 'filled': 0, 'complete_items': 0})
    # Discipline-wise, same shape as the Mandatory report summary (over ALL items, complete ones too)
    keys = ('total_items', 'items', 'required', 'completed', 'incomplete_fields')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    items = []
    for code, (kind, rec_id, template_id) in basis.items():
        required = attrs_by_t.get(template_id)
        if not required:
            continue
        n_filled = counts[kind].get(rec_id, NO_COUNTS)[1]
        remaining = len(required) - n_filled
        p = per[template_id]
        p['items'] += 1
        p['required'] += len(required)
        p['filled'] += n_filled
        p['complete_items'] += remaining == 0
        disc = discipline_of.get(code) or ''
        d = by_disc[disc]
        d['total_items'] += 1
        d['required'] += len(required)
        d['completed'] += n_filled
        if remaining:
            d['items'] += 1
            d['incomplete_fields'] += remaining
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'required': len(required), 'completed': n_filled, 'incomplete': remaining,
                          'completion_pct': _pct(n_filled, len(required))})
    items.sort(key=lambda i: i['material_code'])
    summary = [{'discipline': d, **v, 'complete_items': v['total_items'] - v['items']}
               for d, v in sorted(by_disc.items())]
    summary_total = {'discipline': 'Total',
                     **{k: sum(s[k] for s in summary) for k in keys + ('complete_items',)}}

    classifications = []
    for cm in (ClassificationMaster.objects.select_related('noun', 'modifier1', 'modifier2', 'modifier3')
               .order_by('template_id')):
        p = per.get(cm.template_id, {'items': 0, 'required': 0, 'filled': 0, 'complete_items': 0})
        classifications.append({
            'template_id': cm.template_id,
            'noun': cm.noun.noun_name if cm.noun else '',
            'modifier1': cm.modifier1.modifier_name if cm.modifier1 else '',
            'modifier2': cm.modifier2.modifier_name if cm.modifier2 else '',
            'modifier3': cm.modifier3.modifier_name if cm.modifier3 else '',
            'attributes': len(attrs_by_t.get(cm.template_id, ())),
            'mandatory_attributes': len(mand_by_t.get(cm.template_id, ())),
            'items': p['items'],
            'required': p['required'],
            'filled': p['filled'],
            'remaining': p['required'] - p['filled'],
            'completion_pct': _pct(p['filled'], p['required']),
            'complete_items': p['complete_items'],
        })
    t = {k: sum(c[k] for c in classifications) for k in ('items', 'required', 'filled', 'remaining', 'complete_items')}
    total = {'template_id': 'Total', **t, 'completion_pct': _pct(t['filled'], t['required'])}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'classifications': classifications, 'classifications_total': total,
            'mandatory': mand_by_t, 'placeholders': placeholders}


@_cached_report(*MATRIX_REPORT_TABLES)
def build_placeholder_report(refresh=False):
    """
    Placeholder Detection: per item, the values of its matrix attributes (mandatory and
    non-mandatory; Additional Information excluded) that are placeholders (PLACEHOLDER_VALUES).
    checked = attributes with a value, placeholders = those holding a placeholder, valid = the rest.
    Items with at least one placeholder are listed; items without values are counted only.
    """
    placeholders = _placeholder_value_ids()
    basis, discipline_of = _item_basis(refresh)
    attrs_by_t, mand_by_t = _matrix_config()
    counts = _matrix_counts(placeholders, refresh)

    keys = ('total_items', 'items', 'checked', 'valid', 'placeholders', 'mandatory_placeholders')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    items = []
    for code, (kind, rec_id, template_id) in basis.items():
        if not attrs_by_t.get(template_id):
            continue
        checked, valid, mand_checked, mand_valid = counts[kind].get(rec_id, NO_COUNTS)
        ph, mand_ph = checked - valid, mand_checked - mand_valid
        disc = discipline_of.get(code) or ''
        d = by_disc[disc]
        d['total_items'] += 1
        d['checked'] += checked
        d['valid'] += valid
        d['placeholders'] += ph
        d['mandatory_placeholders'] += mand_ph
        if ph:
            d['items'] += 1
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'checked': checked, 'valid': valid,
                          'placeholders': ph, 'mandatory_placeholders': mand_ph})
    items.sort(key=lambda i: i['material_code'])
    summary = [{'discipline': d, **v, 'clean_items': v['total_items'] - v['items']}
               for d, v in sorted(by_disc.items())]
    summary_total = {'discipline': 'Total', **{k: sum(s[k] for s in summary) for k in keys + ('clean_items',)}}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'mandatory': mand_by_t, 'placeholders': placeholders}


@_cached_report(AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue,
                DisciplineMaster, ItemMaster, ItemMasterAttribute, ItemSource, ValueMaster)
def build_source_gap_report(refresh=False):
    """
    Source Gap Report: enriched records (ItemMaster) whose attribute values have no supporting
    source reference. A reference = a Data Source selected (any Data Source Master entry: Document
    URLs, Video Links, Vendor, SAP, ...) or a non-blank URL on the attribute. Attribute values
    follow the other reports: real values only (no placeholders), Additional Information excluded.
    A record is listed when it has at least one value and none of its values has a reference.
    """
    placeholders = _placeholder_value_ids()
    excluded = _excluded_attribute_ids()
    mand = _mandatory_config()
    discipline_of = _source_items(refresh=refresh)[1]

    per_rec = defaultdict(lambda: {'values': 0, 'with_source': 0})
    for rec_id, attr_id, value_id, ds_id, url in (ItemMasterAttribute.objects
                                                  .filter(value__isnull=False)
                                                  .exclude(attribute_id__in=excluded)
                                                  .values_list('template_id', 'attribute_id', 'value_id',
                                                               'datasource_id', 'dataURL')):
        if value_id in placeholders:
            continue
        p = per_rec[rec_id]
        p['values'] += 1
        p['with_source'] += bool(ds_id or (url or '').strip())

    # items = records with a source gap; sourced_items = records with at least one referenced value
    keys = ('total_items', 'items', 'sourced_items', 'values', 'with_source', 'without_source')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    items = []
    for rec_id, code, template_id in ItemMaster.objects.values_list('id', 'item_code_id', 'template_id'):
        p = per_rec.get(rec_id, {'values': 0, 'with_source': 0})
        without = p['values'] - p['with_source']
        disc = discipline_of.get(code) or ''
        d = by_disc[disc]
        d['total_items'] += 1
        d['values'] += p['values']
        d['with_source'] += p['with_source']
        d['without_source'] += without
        d['sourced_items'] += p['with_source'] > 0
        if p['values'] and not p['with_source']:
            d['items'] += 1
            items.append({'material_code': code, 'basis': ENRICHED, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'values': p['values'], 'with_source': p['with_source'], 'without_source': without})
    items.sort(key=lambda i: i['material_code'])
    summary = [{'discipline': d, **v} for d, v in sorted(by_disc.items())]
    summary_total = {'discipline': 'Total', **{k: sum(s[k] for s in summary) for k in keys}}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'mandatory': mand, 'placeholders': placeholders}


@_cached_report(*MATRIX_REPORT_TABLES, ManufacturerDetails, ManufacturerReferenceDetails)
def build_exact_duplicate_report(refresh=False):
    """
    Exact Duplicate: material codes that share the same Manufacturer + Part Number (Manufacturer
    Reference Details; part number compared normalized with models.normalize: case, spaces,
    _ / - ignored).
      groups: each Manufacturer + Part Number used by 2 or more material codes is one group.
      items:  the distinct material codes in those groups. A code with several shared part numbers
              belongs to several groups: it is listed once per group but counted once here.
    Read-only.
    """
    from .models import normalize
    placeholders = _placeholder_value_ids()
    mand = _mandatory_config()
    basis, discipline_of = _item_basis(refresh)

    # material codes per Manufacturer + normalized Part Number
    pairs = defaultdict(set)
    pair_label = {}
    for code, mfr_id, mfr_name, pn in ManufacturerReferenceDetails.objects.values_list(
            'material_number', 'manufacturer_id', 'manufacturer__manufacturer_name', 'manufacturer_part_number'):
        npn = normalize(pn)
        if code and mfr_id and npn:
            pairs[(mfr_id, npn)].add(code)
            pair_label.setdefault((mfr_id, npn), (mfr_name or '', pn))
    ordered = sorted(((sorted(codes), key) for key, codes in pairs.items() if len(codes) > 1),
                     key=lambda g: (g[0][0], g[1]))
    dup_codes = {code for members, _ in ordered for code in members}

    # codes linked through shared groups (union-find): one code per linked set is kept, the rest are redundant
    parent = {code: code for code in dup_codes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for members, _ in ordered:
        for code in members[1:]:
            parent[find(code)] = find(members[0])

    def item_basis(code):
        return basis.get(code, (NONE, None, None))  # no record and no template

    # number of attribute values per record of the duplicate items
    excluded = _excluded_attribute_ids()
    value_count = {}
    for kind, model in ((EXISTING, ClassificationValueAttribute), (ENRICHED, ItemMasterAttribute)):
        rec_ids = [item_basis(code)[1] for code in dup_codes if item_basis(code)[0] == kind]
        for start in range(0, len(rec_ids), 1000):
            filled = defaultdict(set)
            for rec_id, attr_id in (model.objects.filter(template_id__in=rec_ids[start:start + 1000], value__isnull=False)
                                    .exclude(attribute_id__in=excluded).values_list('template_id', 'attribute_id')):
                filled[rec_id].add(attr_id)
            value_count.update({(kind, rec_id): len(attr_ids) for rec_id, attr_ids in filled.items()})

    items, disc_groups = [], defaultdict(set)
    for n, (members, key) in enumerate(ordered, start=1):
        group_id = f'DUP-{n:05d}'
        mfr_name, pn = pair_label[key]
        for code in members:
            kind, rec_id, template_id = item_basis(code)
            disc = discipline_of.get(code) or ''
            disc_groups[disc].add(group_id)
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'row_key': f'{group_id}|{code}',
                          'group_id': group_id, 'group_size': len(members),
                          'manufacturer': mfr_name, 'part_number': pn,
                          'attribute_values': value_count.get((kind, rec_id), 0)})

    total_by_disc = defaultdict(int)
    for disc in discipline_of.values():
        total_by_disc[disc or ''] += 1
    in_dup, linked_sets = defaultdict(int), defaultdict(set)
    for code in dup_codes:
        disc = discipline_of.get(code) or ''
        in_dup[disc] += 1
        linked_sets[disc].add(find(code))
    summary = [{'discipline': d, 'total_items': total_by_disc[d], 'items': in_dup[d],
                'unique_items': total_by_disc[d] - in_dup[d], 'groups': len(disc_groups[d]),
                'redundant_items': in_dup[d] - len(linked_sets[d])}
               for d in sorted(total_by_disc)]
    total_items = sum(s['total_items'] for s in summary)
    summary_total = {'discipline': 'Total',
                     'total_items': total_items,
                     'items': len(dup_codes),
                     'unique_items': total_items - len(dup_codes),
                     'groups': len(ordered),  # distinct groups (a group can span disciplines)
                     'redundant_items': len(dup_codes) - len({find(code) for code in dup_codes})}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'mandatory': mand, 'placeholders': placeholders}


def _value_keys(model, excluded, ignored_values, same_values):
    """
    {record_id: key of its set of (attribute, value)}, made by PostgreSQL: records with equal keys have
    exactly the same values. Records without any value to compare are absent.
    ignored_values: value ids left out; same_values: ((value_id, value_id with the same text), ...).
    """
    with connection.cursor() as cursor:
        cursor.execute(f"""
            SELECT a.template_id,
                   md5(string_agg(DISTINCT a.attribute_id || ':' || COALESCE(s.same_id, a.value_id), ','))
            FROM {model._meta.db_table} a
            LEFT JOIN unnest(%(ids)s::bigint[], %(same_ids)s::bigint[]) AS s(id, same_id) ON s.id = a.value_id
            WHERE a.value_id IS NOT NULL
              AND a.attribute_id <> ALL(%(excluded)s::bigint[]) AND a.value_id <> ALL(%(ignored)s::bigint[])
            GROUP BY a.template_id""", {
                'ids': [v for v, _ in same_values], 'same_ids': [s for _, s in same_values],
                'excluded': list(excluded), 'ignored': list(ignored_values)})
        return dict(cursor.fetchall())


@_shared_part(ClassificationValueAttribute)
def _existing_value_keys(excluded, ignored_values, same_values):
    return _value_keys(ClassificationValueAttribute, excluded, ignored_values, same_values)


@_cached_report(*MATRIX_REPORT_TABLES)
def build_attribute_duplicate_report(refresh=False):
    """
    Attribute Duplicate: material codes with exactly the same attribute values, compared across all
    material codes (manufacturer, part number, description and template are not considered).
    Values: Enriched first, otherwise Existing; compared by value text (case and outer spaces ignored).
    Additional Information, empty and placeholder values are ignored; an item without any real value is
    never a duplicate. Each material code is in at most one group. Read-only.
    """
    placeholders = _placeholder_value_ids()
    excluded = _excluded_attribute_ids()
    mand = _mandatory_config()
    basis, discipline_of = _item_basis(refresh)

    # Value Master can hold the same text under several ids: map each id to the first id with that text
    value_text, first_id, same_value, ignored = {}, {}, {}, set()
    for value_id, text in (ValueMaster.objects.order_by('id').values_list('id', 'item_value_description')
                           .iterator(chunk_size=20000)):
        text = (text or '').strip()
        if text and value_id not in placeholders:
            same_value[value_id] = first_id.setdefault(text.upper(), value_id)
            value_text.setdefault(same_value[value_id], text)
        else:
            ignored.add(value_id)
    same_values = tuple((v, s) for v, s in same_value.items() if v != s)

    keys = {EXISTING: _existing_value_keys(excluded, ignored, same_values, refresh=refresh),
            ENRICHED: _value_keys(ItemMasterAttribute, excluded, ignored, same_values),
            NONE: {}}
    by_values = defaultdict(list)
    for code, (kind, rec_id, _template_id) in basis.items():
        key = keys[kind].get(rec_id)
        if key:
            by_values[key].append(code)
    ordered = sorted(sorted(codes) for codes in by_values.values() if len(codes) > 1)

    # {(attribute, value), ...} of each group, read from its first material
    values = {EXISTING: defaultdict(set), ENRICHED: defaultdict(set)}
    for kind, model in ((EXISTING, ClassificationValueAttribute), (ENRICHED, ItemMasterAttribute)):
        for ids in _chunks(basis[members[0]][1] for members in ordered if basis[members[0]][0] == kind):
            for rec_id, attr_id, value_id in (model.objects.filter(template_id__in=ids, value__isnull=False)
                                              .exclude(attribute_id__in=excluded)
                                              .values_list('template_id', 'attribute_id', 'value_id')):
                if value_id in same_value:
                    values[kind][rec_id].add((attr_id, same_value[value_id]))

    attr_name = dict(AttributeMaster.objects.values_list('id', 'attribute_value'))
    items, disc_groups, in_dup = [], defaultdict(set), defaultdict(int)
    for n, members in enumerate(ordered, start=1):
        group_id = f'ATT-{n:05d}'
        kind, rec_id, _template_id = basis[members[0]]
        vals = values[kind][rec_id]
        text = '; '.join(sorted(f'{attr_name.get(attr_id, "")}: {value_text[value_id]}' for attr_id, value_id in vals))
        for code in members:
            kind, rec_id, template_id = basis[code]
            disc = discipline_of.get(code) or ''
            disc_groups[disc].add(group_id)
            in_dup[disc] += 1
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'group_id': group_id, 'group_size': len(members),
                          'attribute_values': len(vals), 'attribute_text': text})

    total_by_disc = defaultdict(int)
    for disc in discipline_of.values():
        total_by_disc[disc or ''] += 1
    summary = [{'discipline': d, 'total_items': total_by_disc[d], 'items': in_dup[d],
                'unique_items': total_by_disc[d] - in_dup[d], 'groups': len(disc_groups[d]),
                'redundant_items': in_dup[d] - len(disc_groups[d])}
               for d in sorted(total_by_disc)]
    summary_total = {'discipline': 'Total',
                     'total_items': len(discipline_of),
                     'items': len(items),
                     'unique_items': len(discipline_of) - len(items),
                     'groups': len(ordered),  # distinct groups (a group can span disciplines)
                     'redundant_items': len(items) - len(ordered)}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'mandatory': mand, 'placeholders': placeholders}


NEW_ATTRIBUTE, CORRECTED_VALUE = 'New Attribute', 'Corrected Existing Value'


def _chunks(values, size=1000):
    values = list(values)
    for start in range(0, len(values), size):
        yield values[start:start + size]


def _attribute_values(model, record_ids, placeholders):
    """
    {record_id: {attribute_id: {'name', 'seq', 'shown': [every value text], 'real': {TEXT: text}}}}.
    real = not empty and not a placeholder, keyed by the trimmed upper-case text used to compare.
    """
    out = defaultdict(dict)
    for ids in _chunks(record_ids):
        for rec_id, attr_id, name, seq, value_id, text in model.objects.filter(template_id__in=ids).values_list(
                'template_id', 'attribute_id', 'attribute__attribute_value', 'sequence_number',
                'value_id', 'value__item_value_description'):
            entry = out[rec_id].setdefault(attr_id, {'name': name, 'seq': seq, 'shown': [], 'real': {}})
            text = (text or '').strip()
            if text:
                entry['shown'].append(text)
                if value_id not in placeholders:
                    entry['real'].setdefault(text.upper(), text)
    return out


def _enriched_attributes(original, latest):
    """
    Attributes whose latest real values include one the original does not have, in sequence order:
    [{attribute, original_value, enriched_value, enrichment_type}]. One entry per attribute.
    """
    rows = []
    for attr_id, new in sorted(latest.items(), key=lambda kv: kv[1]['seq']):
        old = original.get(attr_id) or {'shown': [], 'real': {}}
        if set(new['real']) - set(old['real']):
            rows.append({'attribute': new['name'],
                         'original_value': ', '.join(old['shown']),
                         'enriched_value': ', '.join(new['real'].values()),
                         'enrichment_type': CORRECTED_VALUE if old['real'] else NEW_ATTRIBUTE})
    return rows


def _manufacturer_refs(model, codes):
    """{material_code: ('mfr; mfr', 'part; part')}: the item's references, in the same order."""
    refs = defaultdict(list)
    for ids in _chunks(codes):
        for code, mfr, pn in (model.objects.filter(material_number__in=ids).order_by('id')
                              .values_list('material_number', 'manufacturer__manufacturer_name',
                                           'manufacturer_part_number')):
            if (mfr or '', pn or '') not in refs[code]:
                refs[code].append((mfr or '', pn or ''))
    return {code: ('; '.join(m for m, _ in r), '; '.join(p for _, p in r)) for code, r in refs.items()}


@_cached_report(AttributeMaster, ClassificationValue, ClassificationValueAttribute, DisciplineMaster, ItemMaster,
                ItemMasterAttribute, ItemMasterManufacturerReference, ItemSource, ManufacturerDetails,
                ManufacturerReferenceDetails, ValueMaster, get_user_model())
def build_value_addition_report(refresh=False):
    """
    Value Edition: what users enriched compared with the client's original data.
      original: the client's Existing record (ClassificationValue);
      latest:   the item's Enriched record (ItemMaster).
    An attribute counts (once per material) when its latest real value differs from the original:
    newly added (original empty, placeholder or absent) or corrected. Removed values do not count.
    Enriched By / Enrichment Date: last save of the item's Enriched record (attribute rows are
    recreated on every save and keep no user of their own). Read-only.
    """
    placeholders = _placeholder_value_ids()

    latest_of = {}      # {material_code: its latest ItemMaster}
    for r in ItemMaster.objects.order_by('id').values('id', 'item_code_id', 'classification_id',
                                                      'created_by', 'modified_by', 'modified_date'):
        latest_of[r['item_code_id']] = r

    # items not linked to a client record: their latest ClassificationValue, if any
    fallback = {}
    for ids in _chunks(code for code, r in latest_of.items() if not r['classification_id']):
        fallback.update(ClassificationValue.objects.filter(item_code_id__in=ids)
                        .order_by('id').values_list('item_code_id', 'id'))
    original_of = {code: r['classification_id'] or fallback.get(code) for code, r in latest_of.items()}

    latest = _attribute_values(ItemMasterAttribute, [r['id'] for r in latest_of.values()], placeholders)
    original = _attribute_values(ClassificationValueAttribute, {i for i in original_of.values() if i}, placeholders)

    details = {}
    for ids in _chunks(latest_of):
        details.update(item_details(ids))

    enriched, attributes_total = {}, defaultdict(int)
    for code, r in latest_of.items():
        values = latest.get(r['id'], {})
        attributes_total[(details.get(code) or {}).get('discipline_name') or ''] += len(values)
        rows = _enriched_attributes(original.get(original_of[code], {}), values)
        if rows:
            enriched[code] = rows

    # Enriched manufacturer references first, otherwise the client's
    mfr_refs = _manufacturer_refs(ManufacturerReferenceDetails, enriched)
    mfr_refs.update(_manufacturer_refs(ItemMasterManufacturerReference, enriched))
    users = dict(get_user_model().objects.values_list('id', 'username'))

    materials = []
    for code in sorted(enriched):
        r, d, rows = latest_of[code], details.get(code) or {}, enriched[code]
        user_id = r['modified_by'] or r['created_by']
        new = sum(a['enrichment_type'] == NEW_ATTRIBUTE for a in rows)
        mfr, pn = mfr_refs.get(code, ('', ''))
        materials.append({
            'material_code': code, 'short_desc': d.get('short_desc') or '',
            'discipline': d.get('discipline_name') or '', 'manufacturer': mfr, 'part_number': pn,
            'attributes_enriched': len(rows), 'new_attributes': new, 'corrected_attributes': len(rows) - new,
            'enriched_by': users.get(user_id) or (f'User {user_id}' if user_id else ''),
            'enriched_date': r['modified_date'], 'attributes': rows,
        })

    total_by_disc = defaultdict(int)
    for disc in ItemSource.objects.values_list('discipline__discipline', flat=True).iterator(chunk_size=20000):
        total_by_disc[disc or ''] += 1
    summary = []
    for disc in sorted(total_by_disc):
        rows = [m for m in materials if m['discipline'] == disc]
        summary.append({'discipline': disc, 'total_items': total_by_disc[disc],
                        'materials_enriched': len(rows), 'attributes_total': attributes_total[disc],
                        **{k: sum(m[k] for m in rows)
                           for k in ('attributes_enriched', 'new_attributes', 'corrected_attributes')}})
    total = {k: sum(x[k] for x in summary) for k in (
        'total_items', 'materials_enriched', 'attributes_total',
        'attributes_enriched', 'new_attributes', 'corrected_attributes')}
    return {'summary': summary, 'summary_total': {'discipline': 'Total', **total}, 'materials': materials}


def value_addition_rows(data, discipline=None):
    """(materials, attribute records) of build_value_addition_report(), optionally for one discipline."""
    materials = [m for m in data['materials'] if discipline is None or m['discipline'] == discipline]
    records = [{**{k: v for k, v in m.items() if k != 'attributes'}, **a} for m in materials for a in m['attributes']]
    records.sort(key=lambda r: (r['attribute'], r['material_code']))
    return materials, records
