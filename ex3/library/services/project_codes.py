"""
Codes of Project 1101 (MM Auto Generate).

    Material Code (12 digits) = Class Code (4) + Discipline Code (2) + Part Number Indicator (2) + Serial (4)

Class Codes start at 1000, Discipline Codes at 01; both are given once and never change. The serial is one sequence for
the whole project (ProjectSerial). Its row is locked until the material is saved, so users saving at the same moment
wait for each other: every material gets its own number, and a save that fails uses none.
"""
from django.db import connection, transaction
from django.db.models import Max

FIRST_CLASS_CODE, LAST_CLASS_CODE = 1000, 9999
LAST_DISCIPLINE_CODE = 99
LAST_SERIAL = 9999
WITH_PART_NUMBER, WITHOUT_PART_NUMBER = '00', '01'

_CODES_LOCK = 1101001       # pg advisory lock: one session at a time gives out Class / Discipline Codes


class CodeError(Exception):
    """A code cannot be given out; the message is shown to the user."""


def _assign(model, field, first, last, width, order, label):
    """Next free codes for the rows of `model` that have none yet."""
    if not model.objects.filter(**{f'{field}__isnull': True}).exists():
        return 0
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [_CODES_LOCK])
        rows = list(model.objects.filter(**{f'{field}__isnull': True}).order_by(*order).only('id'))
        highest = model.objects.aggregate(m=Max(field))['m']      # fixed width digits: text order = number order
        code = int(highest) + 1 if highest else first
        if code + len(rows) - 1 > last:
            raise CodeError(f'No {label} left: the last one is {last}.')
        for row in rows:
            setattr(row, field, str(code).zfill(width))
            code += 1
        model.objects.bulk_update(rows, [field], batch_size=1000)
        return len(rows)


def assign_class_codes(ClassMaster=None):
    if ClassMaster is None:
        from library.models import ClassMaster
    return _assign(ClassMaster, 'class_code', FIRST_CLASS_CODE, LAST_CLASS_CODE, 4, ('class_name', 'id'), 'Class Code')


def assign_discipline_codes(DisciplineMaster=None):
    if DisciplineMaster is None:
        from library.models import DisciplineMaster
    return _assign(DisciplineMaster, 'discipline_code', 1, LAST_DISCIPLINE_CODE, 2, ('id',), 'Discipline Code')


def build_material_code(class_code, discipline_code, has_part_number, serial):
    code = f'{class_code}{discipline_code}{WITH_PART_NUMBER if has_part_number else WITHOUT_PART_NUMBER}{serial:04d}'
    if len(code) != 12 or not (code.isascii() and code.isdigit()):
        raise CodeError(f'Material Code {code} is not 12 digits.')
    return code


def next_material_code(project_code, class_code, discipline_code, has_part_number):
    """(material code, serial) for a new material. Call inside the transaction that saves the material: the
    sequence stays locked until it ends."""
    from library.models import ItemSource, ProjectMaterial, ProjectSerial
    if not connection.in_atomic_block:
        raise RuntimeError('next_material_code() needs a transaction')
    ProjectSerial.objects.get_or_create(project_code=project_code)
    counter = ProjectSerial.objects.select_for_update().get(project_code=project_code)
    serial = counter.last_serial
    while True:
        serial += 1
        if serial > LAST_SERIAL:
            raise CodeError(f'All {LAST_SERIAL} serial numbers of Project {project_code} are used. '
                            'No new Material Code can be generated.')
        code = build_material_code(class_code, discipline_code, has_part_number, serial)
        # Project 1100 has 12-digit codes too: a code already used there is never given out again
        if not (ItemSource.objects.filter(material_code=code).exists()
                or ProjectMaterial.objects.filter(material_code=code).exists()):
            break
    counter.last_serial = serial
    counter.save(update_fields=['last_serial'])
    return code, serial
