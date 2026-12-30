"""
HERS Numbers of Project 1101: 210100000001, 210100000002, ... (12 digits), kept in ProjectHersNumber.

One number per Manufacturer Name + Part Number, generated only by the tick of a manufacturer row (hers-number/ in
project_views.py); the same pair gets the same number again everywhere in the project. The HERS Numbers of Project 1100 are neither read nor used; they end far below.
"""
from django.db import connection
from django.db.models import Max, Q

from library.services.project_codes import CodeError

FIRST_HERS_NUMBER, LAST_HERS_NUMBER = 210100000001, 210199999999

_HERS_LOCK = 1101002        # pg advisory lock: one save at a time gives out HERS Numbers


def key(text):
    """Capitals and spaces make no difference: ' thqb  32060' is THQB 32060."""
    return ' '.join(str(text or '').split()).upper()


def _find(project_code, maker, name_key, part_key):
    """The number of this pair. A manufacturer renamed in the master keeps its numbers."""
    same = Q(name_key=name_key)
    if maker is not None:
        same |= Q(manufacturer=maker)
    from library.models import ProjectHersNumber
    rows = list(ProjectHersNumber.objects.filter(same, project_code=project_code, part_key=part_key).order_by('id'))
    return next((r for r in rows if r.name_key == name_key), rows[0] if rows else None)


def known_hers_numbers(project_code, references):
    """Sets 'hers_number' on every reference (validated data of the form) from the numbers given out so far; empty when
    there is none. Used when a material is saved, which never generates a number."""
    for ref in references or []:
        row = _find(project_code, ref.get('manufacturer'), key(ref['manufacturer_name']),
                    key(ref['manufacturer_part_number']))
        ref['hers_number'] = row.hers_number if row else ''


def give_hers_number(project_code, ref, user_id):
    """HERS Number of one manufacturer row (validated data); a new one is saved at once. Call inside a transaction:
    the numbers stay locked until it ends, so users at the same moment never get the same one."""
    from library.models import ProjectHersNumber
    if not connection.in_atomic_block:
        raise RuntimeError('give_hers_number() needs a transaction')
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [_HERS_LOCK])
    maker, name, part = ref.get('manufacturer'), ref['manufacturer_name'], ref['manufacturer_part_number']
    row = _find(project_code, maker, key(name), key(part))
    if row is None:
        # fixed width digits: text order = number order
        last = ProjectHersNumber.objects.filter(
            hers_number__gte=str(FIRST_HERS_NUMBER), hers_number__lte=str(LAST_HERS_NUMBER),
        ).aggregate(m=Max('hers_number'))['m']
        number = int(last) + 1 if last else FIRST_HERS_NUMBER
        if number > LAST_HERS_NUMBER:
            raise CodeError(f'No HERS Number left: the last one is {LAST_HERS_NUMBER}.')
        row = ProjectHersNumber.objects.create(
            project_code=project_code, hers_number=str(number), manufacturer=maker, manufacturer_name=name,
            manufacturer_number=maker.manufacturer_code if maker else '', manufacturer_part_number=part,
            name_key=key(name), part_key=key(part), created_by=user_id, modified_by=user_id)
    return row.hers_number
