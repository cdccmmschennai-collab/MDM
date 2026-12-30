"""
Class table (ClassMaster): every Noun + Modifier 1-3 combination used by a Classification Master
template, with its name made by joining the Noun and Modifier names.

    Noun "BREAKER", Modifier 1 "CIRCUIT", Modifier 2/3 empty  ->  "BREAKER CIRCUIT"

sync_classes() makes the table match the templates:
  - adds new combinations (no duplicates: one row per combination, combo_key is unique),
  - refreshes class names when a Noun or Modifier was renamed,
  - marks combinations no template uses any more as inactive (rows are kept, never deleted).

It is cheap (one row per template) and runs whenever the Class list is requested, so templates
added by Excel upload (bulk_create, which skips save signals) appear without any extra step.
Model classes can be passed in, so the same code runs inside migrations (historical models).
"""
import re

from django.utils import timezone

# Placeholder modifier names that mean "no modifier" (never part of a class name):
# empty, or only dashes, e.g. "-", "--", "---" (Modifier Master has such rows)
NONE_NAME = re.compile(r'^[\s\-–—]*$')


def combo_key(noun_id, m1_id, m2_id, m3_id):
    """Unique key of one combination; an empty modifier is 0."""
    return f'{noun_id}|{m1_id or 0}|{m2_id or 0}|{m3_id or 0}'


def build_class_name(noun_name, *modifier_names):
    """Noun and Modifier names joined by a space, empty modifiers skipped."""
    parts = [noun_name, *modifier_names]
    return ' '.join(p.strip() for p in parts if p and not NONE_NAME.match(p))[:100]


def sync_classes(ClassMaster=None, ClassificationMaster=None, NounMaster=None, ModifierMaster=None):
    """Bring the Class table in line with Classification Master. Returns counts."""
    if ClassMaster is None:
        from library.models import ClassMaster, ClassificationMaster, ModifierMaster, NounMaster

    combos = set(ClassificationMaster.objects
                 .values_list('noun_id', 'modifier1_id', 'modifier2_id', 'modifier3_id').distinct())
    nouns = dict(NounMaster.objects.values_list('id', 'noun_name'))
    modifiers = dict(ModifierMaster.objects.values_list('id', 'modifier_name'))
    existing = {c.combo_key: c for c in ClassMaster.objects.only('id', 'combo_key', 'class_name', 'is_active')}

    now = timezone.now()
    to_create, to_update, current = [], [], set()
    for noun_id, m1, m2, m3 in combos:
        key = combo_key(noun_id, m1, m2, m3)
        current.add(key)
        name = build_class_name(nouns.get(noun_id, ''), modifiers.get(m1), modifiers.get(m2), modifiers.get(m3))
        row = existing.get(key)
        if row is None:
            to_create.append(ClassMaster(combo_key=key, class_name=name, noun_id=noun_id,
                                         modifier1_id=m1, modifier2_id=m2, modifier3_id=m3, is_active=True))
        elif row.class_name != name or not row.is_active:
            row.class_name, row.is_active, row.modified_date = name, True, now
            to_update.append(row)

    deactivated = 0
    for key, row in existing.items():
        if key not in current and row.is_active:
            row.is_active, row.modified_date = False, now
            to_update.append(row)
            deactivated += 1

    if to_create:
        # ignore_conflicts: a sync running at the same moment may have added the same combination
        ClassMaster.objects.bulk_create(to_create, batch_size=1000, ignore_conflicts=True)
    if to_update:
        ClassMaster.objects.bulk_update(to_update, ['class_name', 'is_active', 'modified_date'], batch_size=1000)
    return {'created': len(to_create), 'updated': len(to_update) - deactivated, 'deactivated': deactivated,
            'total': len(current)}


# ---------------------------------------------------------------- Class page of Project 1101

class ClassError(Exception):
    """The class cannot be saved; the message is shown to the user."""


def visible_classes():
    """Classes of Project 1101: those of the templates, plus the ones added on its Class page."""
    from django.db.models import Q
    from library.models import ClassMaster
    return ClassMaster.objects.filter(Q(is_active=True) | Q(is_manual=True))


def templates_by_combo():
    """combo_key -> template_id of every Classification Master template."""
    from library.models import ClassificationMaster
    return {combo_key(n, a, b, c): t for t, n, a, b, c in ClassificationMaster.objects.values_list(
        'template_id', 'noun_id', 'modifier1_id', 'modifier2_id', 'modifier3_id')}


# mandatory in Project 1101 for every class that has it, whatever the Project 1100 template says
ALWAYS_MANDATORY = 'TYPE'


def class_attributes(cls):
    """Attributes of the class's template for Project 1101, in order; none for a class without a template."""
    from library.models import ClassificationMasterAttribute
    rows = (ClassificationMasterAttribute.objects
            .filter(template__noun_id=cls.noun_id, template__modifier1_id=cls.modifier1_id,
                    template__modifier2_id=cls.modifier2_id, template__modifier3_id=cls.modifier3_id)
            .order_by('sequence_number', 'id').values('attribute_id', 'attribute__attribute_value', 'mandatory'))
    return [{'attribute': r['attribute_id'], 'attribute_name': r['attribute__attribute_value'],
             'mandatory': r['mandatory'] or r['attribute__attribute_value'].strip().upper() == ALWAYS_MANDATORY}
            for r in rows]


def attribute_values(cls, attribute_id):
    """
    Value dropdown of Project 1101: the values the Project 1100 materials of the class have for this attribute, with
    the number of materials. The same mapping and order as the dropdown of Project 1100 (AttributeValueCountsAPIView in
    library/views.py): existing and enriched records, a value in both counts once, most used first, placeholders last.
    A description that Value Master holds more than once is one entry, with its most used record.
    """
    from django.db.models import Count, Exists, OuterRef
    from library.models import ClassificationValueAttribute, ItemMasterAttribute
    from library.report import PLACEHOLDER_VALUES
    template_id = templates_by_combo().get(cls.combo_key)
    if template_id is None:
        return []
    scope = {'template__template_id': template_id, 'attribute_id': attribute_id, 'value__isnull': False}
    existing = ClassificationValueAttribute.objects.filter(**scope)
    enriched = ItemMasterAttribute.objects.filter(**scope).exclude(Exists(existing.filter(
        value_id=OuterRef('value_id'), template__item_code_id=OuterRef('template__item_code_id'))))
    fields = ('value_id', 'value__item_value_description', 'value__item_value_abbreviation')
    merged = {}
    for source in (existing, enriched):
        rows = source.order_by().values(*fields).annotate(materials=Count('template__item_code', distinct=True))
        for value_id, description, abbreviation, materials in rows.values_list(*fields, 'materials'):
            if (description or '').strip():
                ids = merged.setdefault(description, {})
                ids[value_id] = (ids.get(value_id, (0,))[0] + materials, abbreviation or '')
    data = []
    for description, ids in merged.items():
        value_id = min(ids, key=lambda i: (-ids[i][0], i))
        data.append({'id': value_id, 'item_value_description': description,
                     'item_value_abbreviation': ids[value_id][1], 'material_count': sum(n for n, _ in ids.values())})
    data.sort(key=lambda v: (v['item_value_description'].strip().upper() in PLACEHOLDER_VALUES, -v['material_count'],
                             v['item_value_description']))
    return data


def class_discipline(cls):
    """
    DisciplineMaster id of the class for Project 1101, or None. There is no Class -> Discipline table; the link is in
    the materials of Project 1100 (only read here): the discipline most materials of the class's template have. A few
    materials of another discipline make no difference; without materials, or with a tie, the user selects it.
    """
    from django.db.models import Count
    from library.models import ItemSource
    top = list(ItemSource.objects
               .filter(classification_template__noun_id=cls.noun_id,
                       classification_template__modifier1_id=cls.modifier1_id,
                       classification_template__modifier2_id=cls.modifier2_id,
                       classification_template__modifier3_id=cls.modifier3_id)
               .order_by().values('discipline_id').annotate(n=Count('pk')).order_by('-n')[:2])
    if not top or (len(top) == 2 and top[0]['n'] == top[1]['n']):
        return None
    return top[0]['discipline_id']


def _combination(data):
    """(noun, [modifier1, modifier2, modifier3]) of the request, checked like a Classification Master template."""
    from library.models import ModifierMaster, NounMaster

    def pick(model, field):
        value = data.get(field)
        if value in (None, '', 0, '0'):
            return None
        row = model.objects.filter(pk=value).first() if str(value).isdigit() else None
        if row is None:
            raise ClassError('The selected ' + ('Noun' if model is NounMaster else 'Modifier') + ' does not exist.')
        return row

    noun = pick(NounMaster, 'noun')
    if noun is None:
        raise ClassError('Noun is required.')
    modifiers = [pick(ModifierMaster, f'modifier{i}') for i in (1, 2, 3)]
    if (modifiers[1] and not modifiers[0]) or (modifiers[2] and not modifiers[1]):
        raise ClassError('Select the Modifiers in order: 1, then 2, then 3.')
    if any(NONE_NAME.match(m.modifier_name) for m in modifiers if m):
        raise ClassError('Leave the Modifier empty instead of selecting "---".')
    used = [m.pk for m in modifiers if m]
    if len(used) != len(set(used)):
        raise ClassError('The same Modifier cannot be used more than once.')
    return noun, modifiers


def save_class(instance, data, user_id):
    """
    Adds (instance None) or changes a class on the Class page. A new class = Noun + Modifiers. The combination of a
    class that comes from a template stays as it is: only its name in Project 1101 changes. The Class Code is given
    afterwards (project_codes.assign_class_codes) and never changes.
    """
    from library.models import ClassMaster
    if instance is None or (instance.is_manual and not instance.is_active):
        noun, modifiers = _combination(data)
        key = combo_key(noun.pk, *(m.pk if m else None for m in modifiers))
        other = ClassMaster.objects.filter(combo_key=key).exclude(pk=instance.pk if instance else None).first()
        if other is not None:
            if instance is not None or other.is_active or other.is_manual:
                raise ClassError(f'This class already exists: {other.shown_name}'
                                 + (f' ({other.class_code}).' if other.class_code else '.'))
            instance = other                # its template was removed: back in use, with the code it had
        if instance is None:
            instance = ClassMaster(created_by=user_id, is_active=False)
        instance.is_manual = True
        instance.combo_key, instance.noun = key, noun
        instance.modifier1, instance.modifier2, instance.modifier3 = modifiers
        instance.class_name = build_class_name(noun.noun_name, *(m.modifier_name if m else None for m in modifiers))

    name = ' '.join(str(data.get('class_name') or '').split())
    if len(name) > 100:
        raise ClassError('Class Name can have 100 characters at most.')
    instance.project_class_name = '' if name == instance.class_name else name
    shown = instance.shown_name.lower()
    if any((p or n).lower() == shown for p, n in
           visible_classes().exclude(pk=instance.pk).values_list('project_class_name', 'class_name')):
        raise ClassError(f'Another class is already named {instance.shown_name}.')
    instance.modified_by = user_id
    instance.save()
    return instance
