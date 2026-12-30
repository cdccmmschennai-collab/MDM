"""
Texts of a Project 1101 material that are generated and never typed: Short Description and PO Text.

    Short Description   as in Project 1100: Noun in full, Modifiers, then the values of the class's mandatory
                        attributes, in the order of the class; Modifiers and values in their short form
                        (_short_forms), separated by commas: BREAKER,CKT,MCCB,3P,60A,120/240VAC,10KA
    PO Text             two sections, one line per filled attribute / manufacturer field, in columns (the page shows
                        them in its normal font by splitting the lines at the colon, see project-material-entry.ts);
                        an empty line between two manufacturers:
                            Classification Text:

                            TYPE                 : MOLDED CASE CIRCUIT BREAKER
                            VOLTAGE RATING       : 120/240VAC


                            MPN Text:

                            MANUFACTURER NAME    : GE (GENERAL ELECTRIC)
                            MANUFACTURER NUMBER  : 20005785

A part that would make the Short Description too long is left out as a whole and the next one is tried; nothing is ever
cut. The PO Text always has every filled attribute. Texts that stand for "no value" (NA, ---, ...) are left out, as in the
Placeholder Detection report.
"""
from typing import NamedTuple

from library.report import PLACEHOLDER_VALUES
from library.services.class_master import NONE_NAME, class_attributes

SHORT_LIMIT = 40

# Short forms used in the Project 1100 descriptions that Value Master does not have, or has wrong (PTFE -> RT)
SHORT_FORMS = {
    'MOLDED CASE CIRCUIT BREAKER': 'MCCB',
    'MINIATURE CIRCUIT BREAKER': 'MCB',
    'DIFF PRESS': 'DP',
    'FULLFACE': 'FF',
    'PTFE': 'PTFE',
}


class Row(NamedTuple):
    """One attribute of a material."""
    attribute_id: int | None        # None: deleted from Attribute Master since
    name: str
    text: str
    abbreviation: str = ''          # of the Value Master record; a typed value has none
    mandatory: bool = False         # only read for a deleted attribute; otherwise the class decides


def _real(*texts):
    """The first text that is a real value, or ''."""
    for text in texts:
        text = ' '.join((text or '').split())
        if text and text.upper() not in PLACEHOLDER_VALUES:
            return text
    return ''


def _join(parts, separator, limit):
    out = ''
    for part in filter(None, parts):
        longer = f'{out}{separator}{part}' if out else part
        if len(longer) <= limit:
            out = longer
    return out


def _short_forms(texts):
    """text -> its short form: SHORT_FORMS, else the shortest abbreviation in Value Master (the same description is
    there more than once, often with and without one). A text that has none is missing."""
    from library.models import ValueMaster
    forms = {}
    for text, abbreviation in (ValueMaster.objects.filter(item_value_description__in=set(texts)).order_by('id')
                               .values_list('item_value_description', 'item_value_abbreviation')):
        abbreviation = _real(abbreviation)
        if abbreviation and len(abbreviation) < len(forms.get(text, text)):
            forms[text] = abbreviation
    return {**forms, **SHORT_FORMS}


def short_description(cls, rows):
    """`cls`: the ClassMaster, or None when no class is picked yet."""
    if cls is None:
        return ''
    order = [a['attribute'] for a in class_attributes(cls) if a['mandatory']]
    by_attribute = {r.attribute_id: r for r in rows if r.attribute_id is not None}
    mandatory = [by_attribute[pk] for pk in order if pk in by_attribute]
    mandatory += [r for r in rows if r.attribute_id is None and r.mandatory]
    noun, *modifiers = _full_class(cls) or ['']
    # a placeholder text is only a value when the picked record says so: NA with the abbreviation SODIUM
    values = [_real(r.text) or _real(r.abbreviation) for r in mandatory]
    short = _short_forms([*modifiers, *values])
    return _join([noun, *(short.get(text, text) for text in [*modifiers, *values])], ',', SHORT_LIMIT)


def _full_class(cls):
    """Noun and Modifiers in full."""
    names = [cls.noun.noun_name] + [m.modifier_name for m in (cls.modifier1, cls.modifier2, cls.modifier3) if m]
    return [n.strip() for n in names if not NONE_NAME.match(n)]


CLASSIFICATION_HEADING, MPN_HEADING = 'Classification Text:', 'MPN Text:'

# Lines of a manufacturer in the PO Text, in this order; the names are those of the page's columns
REFERENCE_LINES = (
    ('MANUFACTURER NAME', 'manufacturer_name'), ('MANUFACTURER NUMBER', 'manufacturer_code'),
    ('PART NUMBER', 'manufacturer_part_number'), ('HERS NUMBER', 'hers_number'),
    ('OEM PART NUMBER', 'oem_part_number'), ('OEM MODEL', 'oem_model_number'), ('OEM SERIAL', 'oem_serial_number'),
    ('DRAWING NUMBER', 'drawing_number'), ('POSITION NUMBER', 'position_number'), ('TAG NUMBER', 'tag_number'),
    ('ASSEMBLY NUMBER', 'assembly_number'),
)


def reference_details(ref):
    """[(name, value)] of one manufacturer: a saved ProjectMaterialReference, or validated data of the form."""
    get = ref.get if isinstance(ref, dict) else lambda field: getattr(ref, field, None)
    maker = get('manufacturer')
    code = maker.manufacturer_code if maker else ''
    return [(name, code if field == 'manufacturer_code' else get(field) or '') for name, field in REFERENCE_LINES]


def po_text(rows, manufacturers=()):
    """rows: the attributes; manufacturers: reference_details() of each one. A section without any value is left out."""
    attributes = [(' '.join(r.name.split()), _real(r.text, r.abbreviation)) for r in rows]
    blocks = [[(name, value) for name, value in attributes if value]]
    for details in manufacturers:
        details = [(name, _real(value)) for name, value in details]
        blocks.append([(name, value) for name, value in details if value])
    # one width for both sections: two spaces after the longest name
    width = max((len(name) for block in blocks for name, _ in block), default=0) + 2
    classification, *mpn = ['\n'.join(f'{name:<{width}}: {value}' for name, value in block) for block in blocks]
    sections = ((CLASSIFICATION_HEADING, classification), (MPN_HEADING, '\n\n'.join(b for b in mpn if b)))
    return '\n\n\n'.join(f'{heading}\n\n{text}' for heading, text in sections if text)
