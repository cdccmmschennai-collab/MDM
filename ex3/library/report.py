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
import threading
import time
from collections import defaultdict

from django.db.models import F, Q
from django.db.models.functions import Trim, Upper

from .models import (
    AttributeMaster, ClassificationMasterAttribute, ClassificationValue, ClassificationValueAttribute,
    ItemMaster, ItemMasterAttribute, ItemSource, ValueMaster,
)

# Values that are placeholders, not real values (compared trimmed, case-insensitive)
PLACEHOLDER_VALUES = ['---', 'NA', 'N/A', 'TBD', '.', '0', 'NIL', 'UNKNOWN']
# Attributes left out of all three reports (name starts with this, e.g. ADDITIONAL INFORMATION-1)
EXCLUDED_ATTRIBUTE_PREFIX = 'ADDITIONAL INFORMATION'

ENRICHED, EXISTING, NONE = 'Enriched', 'Existing', 'Not classified'

# Building a report reads every attribute row (millions on large databases) and takes minutes,
# while the screen asks for it again on every page change / tab switch. So each built report is
# kept in memory for REPORT_CACHE_SECONDS; build_x(refresh=True) (the Refresh button) rebuilds it.
# One build at a time per report: concurrent requests wait for that build instead of starting more.
REPORT_CACHE_SECONDS = 15 * 60


def _cached_report(func):
    lock = threading.Lock()
    state = {'data': None, 'built_at': 0.0}

    @functools.wraps(func)
    def wrapper(refresh=False):
        requested_at = time.monotonic()
        with lock:
            fresh = state['data'] is not None and time.monotonic() - state['built_at'] < REPORT_CACHE_SECONDS
            # a refresh that waited for another build started after it asked: use that build
            if fresh and (not refresh or state['built_at'] >= requested_at):
                return state['data']
            state['data'] = func()
            state['built_at'] = time.monotonic()
            return state['data']
    return wrapper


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


def _item_basis():
    """{material_code: (basis, record_id, template_id)}: Enriched > Existing > not classified."""
    basis = {}
    for code, template_id in (ItemSource.objects.exclude(classification_template=None)
                              .values_list('material_code', 'classification_template_id')):
        basis[code] = (NONE, None, template_id)
    for rec_id, code, template_id in (ClassificationValue.objects.order_by('id')
                                      .values_list('id', 'item_code_id', 'template_id')):
        basis[code] = (EXISTING, rec_id, template_id)
    for rec_id, code, template_id in (ItemMaster.objects.order_by('id')
                                      .values_list('id', 'item_code_id', 'template_id')):
        basis[code] = (ENRICHED, rec_id, template_id)
    return basis


def _filled(model, attribute_ids, placeholders):
    """{(record_id, attribute_id)} that have a real value. attribute_ids None = all attributes."""
    qs = model.objects.filter(value__isnull=False)
    if attribute_ids is not None:
        qs = qs.filter(attribute_id__in=attribute_ids)
    return {
        (rec_id, attr_id)
        for rec_id, attr_id, value_id in qs.values_list('template_id', 'attribute_id', 'value_id')
                                           .iterator(chunk_size=20000)
        if value_id not in placeholders
    }


@_cached_report
def build_incomplete_report():
    """Incomplete items (sorted by material code) and the Discipline-wise summary."""
    mand = _mandatory_config()
    placeholders = _placeholder_value_ids()
    basis = _item_basis()
    attribute_ids = set().union(*mand.values()) if mand else set()
    filled = {
        EXISTING: _filled(ClassificationValueAttribute, attribute_ids, placeholders),
        ENRICHED: _filled(ItemMasterAttribute, attribute_ids, placeholders),
        NONE: set(),
    }
    discipline_of = dict(ItemSource.objects.values_list('material_code', 'discipline__discipline'))

    items = []
    # per discipline over ALL items that have mandatory attributes (complete ones too):
    # items = incomplete items; mandatory_required - mandatory_completed = incomplete_fields
    keys = ('total_items', 'items', 'mandatory_required', 'mandatory_completed', 'incomplete_fields')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    for code, (kind, rec_id, template_id) in basis.items():
        required = mand.get(template_id)
        if not required:
            continue
        missing = sum(1 for attr_id in required if (rec_id, attr_id) not in filled[kind])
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
              'group_id', 'group_size', 'manufacturer', 'part_number', 'attribute_values')  # Exact Duplicate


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
    details = {
        r['material_code']: r for r in ItemSource.objects.filter(material_code__in=codes).values(
            'material_code', 'short_desc', 'company_code', uom_code=F('uom__uom_code'),
            discipline_name=F('discipline__discipline'), material_group_desc=F('material_group__material_desc'))
    }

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
                flagged = False  # Exact Duplicate: values are identical across the group, nothing to flag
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


@_cached_report
def build_class_completion():
    """
    Class Attribute Completion: per classification, all attributes of its Attribute Matrix
    (Classification Master attributes: mandatory and non-mandatory; Additional Information excluded)
    required vs filled vs remaining, over every item of that classification (same basis rules).
    """
    from .models import ClassificationMaster
    placeholders = _placeholder_value_ids()
    basis = _item_basis()
    attrs_by_t, mand_by_t = _matrix_config()
    filled = {
        EXISTING: _filled(ClassificationValueAttribute, None, placeholders),
        ENRICHED: _filled(ItemMasterAttribute, None, placeholders),
        NONE: set(),
    }

    discipline_of = dict(ItemSource.objects.values_list('material_code', 'discipline__discipline'))
    per = defaultdict(lambda: {'items': 0, 'required': 0, 'filled': 0, 'complete_items': 0})
    # Discipline-wise, same shape as the Mandatory report summary (over ALL items, complete ones too)
    keys = ('total_items', 'items', 'required', 'completed', 'incomplete_fields')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    items = []
    for code, (kind, rec_id, template_id) in basis.items():
        required = attrs_by_t.get(template_id)
        if not required:
            continue
        n_filled = sum(1 for a in required if (rec_id, a) in filled[kind])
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


def _values(model):
    """{record_id: {attribute_id: value_id}} for rows that have a value."""
    out = defaultdict(dict)
    for rec_id, attr_id, value_id in (model.objects.filter(value__isnull=False)
                                      .values_list('template_id', 'attribute_id', 'value_id')
                                      .iterator(chunk_size=20000)):
        out[rec_id][attr_id] = value_id
    return out


@_cached_report
def build_placeholder_report():
    """
    Placeholder Detection: per item, the values of its matrix attributes (mandatory and
    non-mandatory; Additional Information excluded) that are placeholders (PLACEHOLDER_VALUES).
    checked = attributes with a value, placeholders = those holding a placeholder, valid = the rest.
    Items with at least one placeholder are listed; items without values are counted only.
    """
    placeholders = _placeholder_value_ids()
    basis = _item_basis()
    attrs_by_t, mand_by_t = _matrix_config()
    values = {EXISTING: _values(ClassificationValueAttribute), ENRICHED: _values(ItemMasterAttribute)}
    discipline_of = dict(ItemSource.objects.values_list('material_code', 'discipline__discipline'))

    keys = ('total_items', 'items', 'checked', 'valid', 'placeholders', 'mandatory_placeholders')
    by_disc = defaultdict(lambda: dict.fromkeys(keys, 0))
    items = []
    for code, (kind, rec_id, template_id) in basis.items():
        matrix = attrs_by_t.get(template_id)
        if not matrix:
            continue
        rec_values = values[kind].get(rec_id, {}) if kind != NONE else {}
        checked = [a for a in matrix if a in rec_values]
        ph = [a for a in checked if rec_values[a] in placeholders]
        mand_ph = sum(1 for a in ph if a in mand_by_t.get(template_id, ()))
        disc = discipline_of.get(code) or ''
        d = by_disc[disc]
        d['total_items'] += 1
        d['checked'] += len(checked)
        d['valid'] += len(checked) - len(ph)
        d['placeholders'] += len(ph)
        d['mandatory_placeholders'] += mand_ph
        if ph:
            d['items'] += 1
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'checked': len(checked), 'valid': len(checked) - len(ph),
                          'placeholders': len(ph), 'mandatory_placeholders': mand_ph})
    items.sort(key=lambda i: i['material_code'])
    summary = [{'discipline': d, **v, 'clean_items': v['total_items'] - v['items']}
               for d, v in sorted(by_disc.items())]
    summary_total = {'discipline': 'Total', **{k: sum(s[k] for s in summary) for k in keys + ('clean_items',)}}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'mandatory': mand_by_t, 'placeholders': placeholders}


@_cached_report
def build_source_gap_report():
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
    discipline_of = dict(ItemSource.objects.values_list('material_code', 'discipline__discipline'))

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


@_cached_report
def build_exact_duplicate_report():
    """
    Exact Duplicate: material records that are duplicates of each other because they
      1. share the same Manufacturer + Part Number (Manufacturer Reference Details; part number
         compared normalized with models.normalize: case, spaces, _ / - ignored),
      2. have the identical normalized Material (Short) Description, and
      3. have exactly the same attribute values: same classification template and the same value
         for every attribute (Enriched values first, otherwise Existing; Additional Information
         excluded). Items without any attribute values compare as identical and are marked.
    Records linked through several shared part numbers form one group. Read-only.
    """
    from .models import ManufacturerReferenceDetails, normalize
    placeholders = _placeholder_value_ids()
    excluded = _excluded_attribute_ids()
    mand = _mandatory_config()
    basis = _item_basis()
    src = {r['material_code']: r for r in ItemSource.objects.values(
        'material_code', 'short_desc', 'classification_template_id', disc=F('discipline__discipline'))}

    # 3. attribute-value signature per item: (template, ((attribute, value), ...))
    values = {EXISTING: defaultdict(dict), ENRICHED: defaultdict(dict)}
    for kind, model in ((EXISTING, ClassificationValueAttribute), (ENRICHED, ItemMasterAttribute)):
        for rec_id, attr_id, value_id in (model.objects.exclude(attribute_id__in=excluded)
                                          .values_list('template_id', 'attribute_id', 'value_id')
                                          .iterator(chunk_size=20000)):
            values[kind][rec_id][attr_id] = value_id

    def signature(code):
        kind, rec_id, template_id = basis.get(code, (NONE, None, src.get(code, {}).get('classification_template_id')))
        vals = values[kind].get(rec_id, {}) if kind != NONE else {}
        return (template_id, tuple(sorted(vals.items()))), sum(1 for v in vals.values() if v is not None)

    # 1. items per Manufacturer + normalized Part Number
    pairs = defaultdict(set)
    pair_label = {}
    for code, mfr_id, mfr_name, pn in ManufacturerReferenceDetails.objects.values_list(
            'material_number', 'manufacturer_id', 'manufacturer__manufacturer_name', 'manufacturer_part_number'):
        npn = normalize(pn)
        if code and mfr_id and npn:
            pairs[(mfr_id, npn)].add(code)
            pair_label.setdefault((mfr_id, npn), (mfr_name or '', pn))

    # union-find over items that satisfy 1 + 2 + 3 together
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    sig_cache, matched_pair = {}, {}
    for key, codes in pairs.items():
        if len(codes) < 2:
            continue
        buckets = defaultdict(list)
        for code in codes:
            if code not in sig_cache:
                sig_cache[code] = signature(code)
            buckets[(normalize(src.get(code, {}).get('short_desc') or ''), sig_cache[code][0])].append(code)
        for members in buckets.values():
            if len(members) > 1:
                for code in members:
                    matched_pair.setdefault(code, pair_label[key])
                    parent[find(code)] = find(members[0])

    groups = defaultdict(list)
    for code in parent:
        groups[find(code)].append(code)
    ordered = sorted((sorted(m) for m in groups.values() if len(m) > 1), key=lambda m: m[0])

    items, disc_groups = [], defaultdict(set)
    for n, members in enumerate(ordered, start=1):
        group_id = f'DUP-{n:05d}'
        for code in members:
            kind, rec_id, template_id = basis.get(code, (NONE, None, src.get(code, {}).get('classification_template_id')))
            disc = src.get(code, {}).get('disc') or ''
            disc_groups[disc].add(group_id)
            mfr_name, pn = matched_pair[code]
            items.append({'material_code': code, 'basis': kind, 'record_id': rec_id,
                          'template_id': template_id, 'discipline': disc,
                          'group_id': group_id, 'group_size': len(members),
                          'manufacturer': mfr_name, 'part_number': pn,
                          'attribute_values': sig_cache[code][1]})

    total_by_disc = defaultdict(int)
    for r in src.values():
        total_by_disc[r['disc'] or ''] += 1
    in_dup = defaultdict(int)
    for i in items:
        in_dup[i['discipline']] += 1
    summary = [{'discipline': d, 'total_items': total_by_disc[d], 'items': in_dup[d],
                'unique_items': total_by_disc[d] - in_dup[d], 'groups': len(disc_groups[d]),
                'redundant_items': in_dup[d] - len(disc_groups[d])}
               for d in sorted(total_by_disc)]
    summary_total = {'discipline': 'Total',
                     'total_items': sum(s['total_items'] for s in summary),
                     'items': len(items),
                     'unique_items': sum(s['total_items'] for s in summary) - len(items),
                     'groups': len(ordered),  # distinct groups (a group can span disciplines)
                     'redundant_items': len(items) - len(ordered)}
    return {'summary': summary, 'summary_total': summary_total, 'items': items,
            'mandatory': mand, 'placeholders': placeholders}

