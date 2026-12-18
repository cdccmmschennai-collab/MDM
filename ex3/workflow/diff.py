"""
What a change request would change: the material record as it is now vs the employee's saved change.
Shown to the TL on the review screen. Read-only; names are looked up in bulk.
"""
from library.models import AttributeMaster, ItemMaster, ItemSource, ManufacturerDetails, ValueMaster

HEADER_FIELDS = [
    ('short_desc', 'Short Description'),
    ('company_code', 'Company Code'),
    ('po_text', 'PO Text'),
    ('basic_text', 'Basic Text'),
    ('inspection_text', 'Inspection Text'),
    ('internal_comments', 'Internal Comments'),
]
MF_FIELDS = [
    ('oem_part_number', 'OEM Part Number'), ('oem_model_number', 'OEM Model Number'),
    ('oem_serial_number', 'OEM Serial Number'), ('drawing_number', 'Drawing Number'),
    ('position_number', 'Position Number'), ('tag_number', 'Tag Number'),
    ('assembly_number', 'Assembly Number'), ('hers_number', 'HERS Number'),
]


def _s(value):
    return '' if value is None else str(value).strip()


def _int(value):
    if isinstance(value, dict):
        value = value.get('id')
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _mpn_key(manufacturer_id, mpn):
    return manufacturer_id, ''.join(ch for ch in _s(mpn).upper() if ch.isalnum())


def build_diff(req):
    enriched = (req.payload or {}).get('enriched_data') or {}
    proposed_mf = (req.payload or {}).get('enriched_mf_data') or []
    master = (ItemMaster.objects.filter(item_code_id=req.item_code_id, template_id=req.template_id)
              .order_by('id').first())
    source = ItemSource.objects.filter(material_code=req.item_code_id).first()
    base = master or source

    header = []
    for field, label in HEADER_FIELDS:
        current = _s(getattr(base, field, '')) if base else ''
        proposed = _s(enriched.get(field))
        header.append({'field': field, 'label': label, 'current': current, 'proposed': proposed,
                       'changed': current != proposed})

    # ---- attributes: by attribute id, in the proposed order
    current_attrs = {}
    if master:
        for a in master.attributes.all():
            current_attrs[a.attribute_id] = {'value_id': a.value_id, 'url': _s(a.dataURL)}
    proposed_attrs = {}
    order = []
    for a in sorted(enriched.get('attributes') or [], key=lambda x: _int(x.get('sequence_number')) or 0):
        attr_id = _int(a.get('attribute'))
        if attr_id is None:
            continue
        value_id = _int(a.get('value_id')) or _int(a.get('value'))
        proposed_attrs[attr_id] = {'value_id': value_id, 'url': _s(a.get('dataURL'))}
        order.append(attr_id)
    order += [k for k in current_attrs if k not in proposed_attrs]
    attr_names = dict(AttributeMaster.objects.filter(id__in=order).values_list('id', 'attribute_value'))
    value_ids = {v['value_id'] for v in list(current_attrs.values()) + list(proposed_attrs.values()) if v['value_id']}
    value_names = dict(ValueMaster.objects.filter(id__in=value_ids).values_list('id', 'item_value_description'))
    attributes = []
    for attr_id in order:
        cur, new = current_attrs.get(attr_id), proposed_attrs.get(attr_id)
        if cur and not new:
            change = 'removed'
        elif new and not cur:
            change = 'added' if master else ('added' if new['value_id'] else 'same')
        else:
            change = 'changed' if cur['value_id'] != new['value_id'] or cur['url'] != new['url'] else 'same'
        attributes.append({
            'attribute_id': attr_id,
            'attribute': attr_names.get(attr_id, f'#{attr_id}'),
            'current': value_names.get(cur['value_id'], '') if cur and cur['value_id'] else '',
            'proposed': value_names.get(new['value_id'], '') if new and new['value_id'] else '',
            'current_url': cur['url'] if cur else '',
            'proposed_url': new['url'] if new else '',
            'change': change,
        })

    # ---- manufacturer references: by manufacturer + part number
    current_rows = {}
    if master:
        for r in master.ItemMaster_references.all():
            current_rows[_mpn_key(r.manufacturer_id, r.manufacturer_part_number)] = {
                'manufacturer_id': r.manufacturer_id, 'part_number': _s(r.manufacturer_part_number),
                **{f: _s(getattr(r, f)) for f, _ in MF_FIELDS}}
    proposed_rows = {}
    for r in proposed_mf:
        if not isinstance(r, dict):
            continue
        mid = _int(r.get('manufacturer'))
        proposed_rows[_mpn_key(mid, r.get('manufacturer_part_number'))] = {
            'manufacturer_id': mid, 'part_number': _s(r.get('manufacturer_part_number')),
            **{f: _s(r.get(f)) for f, _ in MF_FIELDS}}
    mf_names = dict(ManufacturerDetails.objects.filter(
        id__in={r['manufacturer_id'] for r in list(current_rows.values()) + list(proposed_rows.values())
                if r['manufacturer_id']}).values_list('id', 'manufacturer_name'))
    manufacturers = []
    for key in list(proposed_rows) + [k for k in current_rows if k not in proposed_rows]:
        cur, new = current_rows.get(key), proposed_rows.get(key)
        row = new or cur
        changes = []
        if cur and new:
            changes = [{'label': label, 'current': cur[f], 'proposed': new[f]}
                       for f, label in MF_FIELDS if cur[f] != new[f]]
        manufacturers.append({
            'manufacturer': mf_names.get(row['manufacturer_id'], ''),
            'part_number': row['part_number'],
            'change': 'removed' if not new else 'added' if not cur else 'changed' if changes else 'same',
            'field_changes': changes,
        })

    return {
        'is_new_enrichment': master is None,
        'mark_completed': bool((req.payload or {}).get('isenrichedCompleted')),
        'header': header,
        'attributes': attributes,
        'manufacturers': manufacturers,
        'changed_count': (sum(h['changed'] for h in header)
                          + sum(a['change'] != 'same' for a in attributes)
                          + sum(m['change'] != 'same' for m in manufacturers)),
    }
