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
