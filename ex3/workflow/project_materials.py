"""
Approval of the materials of Project 1101 (Material Code Generation), with the requests, teams, approvals and history of
services.py. Submit generates the Material Code and sends the material to a Team Leader, then the Project Manager.

What differs from Project 1100:
  - the material goes to the Team Leader of its Discipline (Team.discipline); every user may submit;
  - the material itself holds its data since Submit, so it is locked while it waits for approval and the final approval
    only sets the status. What was submitted is kept on the request (payload), with what was approved before
    (base_snapshot), for the review screen;
  - rejected: the user who submitted it corrects and submits it again; approved: a change is a new request.
The Material Code stays the same through all of this.
"""
from collections import Counter

from . import services
from .models import MaterialChangeRequest as MCR, Team
from .services import WorkflowError, display_name

HEADER_FIELDS = [
    ('short_desc', 'Short Description'), ('class_name', 'Class'), ('discipline', 'Discipline'), ('po_text', 'PO Text'),
    ('basic_text', 'Basic Text'), ('inspection_text', 'Inspection Text'), ('internal_comments', 'Internal Comments'),
]
REFERENCE_FIELDS = [
    ('hers_number', 'HERS Number'), ('oem_part_number', 'OEM Part Number'), ('oem_model_number', 'OEM Model Number'),
    ('oem_serial_number', 'OEM Serial Number'), ('drawing_number', 'Drawing Number'),
    ('position_number', 'Position Number'), ('tag_number', 'Tag Number'), ('assembly_number', 'Assembly Number'),
    ('material_status', 'Material Status'),
]
WAITING = (MCR.SUBMITTED, MCR.PENDING_PM)


def snapshot(material):
    """The material in words, in the two parts of a Project 1100 change (used by migration 0013 too: plain fields only)."""
    cls = material.class_master
    return {
        'enriched_data': {
            **{f: getattr(material, f) for f in ('short_desc', 'po_text', 'basic_text', 'inspection_text',
                                                 'internal_comments')},
            'class_name': cls.project_class_name or cls.class_name,
            'discipline': material.discipline.discipline if material.discipline else '',
            'attributes': [{'attribute_name': a.attribute_name, 'value_text': a.value_text, 'data_url': a.data_url,
                            'source': a.datasource.dataSource_value if a.datasource else ''}
                           for a in material.attributes.select_related('datasource').order_by('sequence_number', 'id')],
        },
        'enriched_mf_data': [
            {f: getattr(r, f) for f in ('manufacturer_name', 'manufacturer_part_number', *dict(REFERENCE_FIELDS))}
            for r in material.references.order_by('id')],
    }


# ---------------------------------------------------------------- the user's side: Save and Submit

def latest_request(material):
    """The request that tells the material's stage, or None (a draft)."""
    return material.change_requests.select_related('author', 'reviewer', 'tl_reviewer').order_by('-id').first()


def is_waiting(material):
    return material.change_requests.filter(status__in=WAITING).exists()


def _refusal(user, req, submit):
    """WorkflowError refusing Save / Submit of a material with this latest request, or None."""
    if req is None:
        return None
    if req.status == MCR.SUBMITTED:
        return WorkflowError('This material is submitted and waiting for Team Leader approval.', 409, 'submitted')
    if req.status == MCR.PENDING_PM:
        return WorkflowError('This material is approved by the Team Leader and waiting for Project Manager approval.',
                             409, 'submitted')
    if req.status == MCR.REJECTED and req.author_id != user.id:
        return WorkflowError(f'This material was returned to {display_name(req.author)}, who corrects and submits it '
                             'again.', 403, 'returned')
    if req.status == MCR.APPROVED and not submit:
        return WorkflowError('This material is approved. Use Submit to send the changes for approval.', 409, 'approved')
    return None


def check_editable(user, material, submit):
    refusal = _refusal(user, latest_request(material), submit)
    if refusal:
        raise refusal


def submit(user, material):
    """Sends the saved material (its row is locked by the caller) to the Team Leader of its discipline."""
    team = Team.objects.filter(discipline_id=material.discipline_id, is_active=True).order_by('id').first()
    if team is None:
        raise WorkflowError(f'There is no team for the discipline {material.discipline.discipline}. '
                            'Ask the Admin to add one.')
    material.refresh_from_db()
    payload = snapshot(material)
    req = material.change_requests.select_for_update(of=('self',)).filter(status=MCR.REJECTED).first()
    if req is None:
        approved = material.change_requests.filter(status=MCR.APPROVED).order_by('-id').first()
        req = MCR.objects.create(project_material=material, author=user, payload=payload,
                                 base_snapshot=approved.payload if approved else None)
    else:
        req.payload = payload
        req.save(update_fields=['payload', 'updated_at'])
    return services._send_to_team_leader(user, req, team)


def state(user, material):
    """For the material's page: the stage, the last remarks and what this user may do."""
    req = latest_request(material)
    return {
        'status': req.status if req else MCR.DRAFT,
        'status_label': req.get_status_display() if req else 'Draft',
        'remarks': req.remarks if req else '',
        'reviewer_name': display_name(req.reviewer or req.tl_reviewer) if req else '',
        'can_save': _refusal(user, req, False) is None,
        'can_submit': _refusal(user, req, True) is None,
        # review and history: for the same people as in Project 1100
        'request': req.id if req and services.visible_requests(user, auto=True).filter(pk=req.pk).exists() else None,
    }


# ---------------------------------------------------------------- the review screen

def _rows(items, key):
    """{key: item}; the same key again (a manufacturer entered twice) is a row of its own."""
    seen, rows = Counter(), {}
    for item in items:
        k = key(item)
        rows[k, seen[k]] = item
        seen[k] += 1
    return rows


def _change(old, new, changed):
    return 'removed' if not new else 'added' if not old else 'changed' if changed else 'same'


def build_diff(req):
    """What was submitted beside what was approved before (nothing the first time), in the format of diff.build_diff."""
    before, after = req.base_snapshot or {}, req.payload
    old, new = before.get('enriched_data') or {}, after['enriched_data']
    header = [{'field': f, 'label': label, 'current': old.get(f, ''), 'proposed': new.get(f, ''),
               'changed': old.get(f, '') != new.get(f, '')} for f, label in HEADER_FIELDS]

    def value(a):
        return a['value_text'] + (f" (Source: {a['source']})" if a['source'] else '') if a else ''

    was, now = (_rows(d.get('attributes') or [], lambda a: a['attribute_name']) for d in (old, new))
    attributes = []
    for i, key in enumerate([*now, *(k for k in was if k not in now)], 1):
        a, b = was.get(key), now.get(key)
        attributes.append({
            'attribute_id': i, 'attribute': key[0], 'current': value(a), 'proposed': value(b),
            'current_url': a['data_url'] if a else '', 'proposed_url': b['data_url'] if b else '',
            'change': _change(a, b, a != b)})

    was, now = (_rows(d.get('enriched_mf_data') or [], lambda r: (r['manufacturer_name'], r['manufacturer_part_number']))
                for d in (before, after))
    manufacturers = []
    for key in [*now, *(k for k in was if k not in now)]:
        a, b = was.get(key), now.get(key)
        details = [{'label': label, 'current': (a or {}).get(f, ''), 'proposed': b[f]}
                   for f, label in REFERENCE_FIELDS if b and (a or {}).get(f, '') != b[f]]
        manufacturers.append({'manufacturer': key[0][0], 'part_number': key[0][1], 'field_changes': details,
                              'change': _change(a, b, bool(details))})
    return {
        'is_new_enrichment': False, 'mark_completed': False,        # notes of Project 1100
        'header': header, 'attributes': attributes, 'manufacturers': manufacturers,
        'changed_count': (sum(h['changed'] for h in header) + sum(a['change'] != 'same' for a in attributes)
                          + sum(m['change'] != 'same' for m in manufacturers)),
    }
