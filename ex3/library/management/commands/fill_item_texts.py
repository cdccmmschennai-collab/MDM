"""
Fill-only loader for the four Item Source texts (Basic Text, Internal Comments, Inspection Text,
PO Text) of EXISTING material records, from a source Excel (.xlsx) or CSV file.

Rules (safe by design):
  * Only existing material codes (mdm_item_source) are touched; unknown codes are reported.
  * A field is filled only when the database value is NULL/blank AND the file value is not blank.
    Existing non-empty values are NEVER overwritten (re-checked inside the update transaction).
  * --dry-run previews everything and writes nothing.
  * Applying writes a backup CSV first (ex3/backups/), then updates in one transaction.
  * --restore <backup.csv> puts the previous (empty) values back, only where the field still holds
    the value this loader wrote (later edits are kept).

    python manage.py fill_item_texts source.xlsx --dry-run
    python manage.py fill_item_texts source.xlsx
    python manage.py fill_item_texts --restore backups/item_texts_YYYYMMDD_HHMMSS.csv

File format: a header row with a material code column ("Material Code" / material_code) and any
of the text columns ("Basic Text", "Internal Comments", "Inspection Text", "PO Text"; case, spaces
and underscores are ignored). Other columns are ignored, so the Item Source upload template or
its export can be used as is.
"""
import csv
import os
import re
from collections import Counter
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from library.models import ItemSource

TEXT_FIELDS = ['basic_text', 'internal_comments', 'inspection_text', 'po_text']
MAX_LEN = 4000  # model max_length of the four text fields
HEADER_ALIASES = {
    'materialcode': 'material_code', 'material': 'material_code', 'itemcode': 'material_code',
    'basictext': 'basic_text',
    'internalcomments': 'internal_comments', 'internalcomment': 'internal_comments',
    'inspectiontext': 'inspection_text',
    'potext': 'po_text', 'purchaseordertext': 'po_text',
}


def _header_key(h):
    return re.sub(r'[\s_]', '', str(h or '')).lower()


def _blank(v):
    return v is None or str(v).strip() == ''


def normalize_code(v):
    """Excel numbers (120001062900.0) and text with spaces/symbols -> '120001062900'."""
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    if re.fullmatch(r'\d+\.0+', s):
        s = s.split('.')[0]
    return re.sub(r'\D', '', s)  # same normalisation as the Manufacturer Reference import


def read_rows(path, sheet=None):
    """[(row_number, {material_code, text fields...}), ...] from .xlsx or .csv."""
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.xlsx', '.xlsm'):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb[sheet] if sheet else wb.active
            return _parse(ws.iter_rows(values_only=True))
        finally:
            wb.close()  # read-only workbooks keep the file open until closed
    if ext == '.csv':
        with open(path, newline='', encoding='utf-8-sig') as f:
            return _parse(csv.reader(f))
    raise CommandError('Source file must be .xlsx or .csv')


def _parse(it):
    header = next(it, None)
    if not header:
        raise CommandError('The file is empty')
    cols = {}
    for idx, h in enumerate(header):
        field = HEADER_ALIASES.get(_header_key(h))
        if field and field not in cols:
            cols[field] = idx
    if 'material_code' not in cols:
        raise CommandError('No "Material Code" column found in the header row')
    if not any(f in cols for f in TEXT_FIELDS):
        raise CommandError('No text column found (Basic Text / Internal Comments / Inspection Text / PO Text)')

    rows = []
    for n, row in enumerate(it, start=2):
        if row is None or all(_blank(c) for c in row):
            continue
        rec = {f: (row[i] if i < len(row) else None) for f, i in cols.items()}
        rows.append((n, rec))
    return rows, [f for f in TEXT_FIELDS if f in cols]


class Command(BaseCommand):
    help = 'Fill empty Basic/Internal/Inspection/PO texts of existing items from a source file (never overwrites).'

    def add_arguments(self, parser):
        parser.add_argument('source', nargs='?', help='Source .xlsx or .csv file')
        parser.add_argument('--dry-run', action='store_true', help='Preview only, write nothing')
        parser.add_argument('--sheet', help='Excel sheet name (default: first sheet)')
        parser.add_argument('--restore', help='Backup CSV of an earlier run: undo it')
        parser.add_argument('--preview', type=int, default=10, help='Rows to preview (default 10)')

    # ------------------------------------------------------------------ plan
    def build_plan(self, rows, fields):
        """-> (changes {(code, field): new_value}, stats Counter, issues [str])"""
        stats, issues = Counter(), []
        file_values = {}  # (code, field) -> value; conflicting duplicates are dropped
        conflicts = set()
        for n, rec in rows:
            code = normalize_code(rec.get('material_code'))
            if not code:
                stats['rows without material code'] += 1
                issues.append(f'row {n}: no material code')
                continue
            for f in fields:
                v = rec.get(f)
                if _blank(v):
                    stats[f'{f}: empty in file'] += 1
                    continue
                v = str(v)
                key = (code, f)
                if key in file_values and file_values[key] != v:
                    conflicts.add(key)
                file_values.setdefault(key, v)
        for key in conflicts:
            file_values.pop(key, None)
            stats[f'{key[1]}: conflicting values in file (skipped)'] += 1
            issues.append(f'{key[0]} {key[1]}: different values in several rows - skipped')

        codes = {c for c, _ in file_values}
        current = {}
        code_list = list(codes)
        for i in range(0, len(code_list), 2000):
            for r in ItemSource.objects.filter(material_code__in=code_list[i:i + 2000]).values('material_code', *fields):
                current[r['material_code']] = r
        unknown = sorted(codes - current.keys())
        if unknown:
            stats['material codes not found in Item Source'] = len(unknown)
            issues += [f'{c}: material code not found in Item Source - skipped' for c in unknown[:50]]

        changes = {}
        for (code, f), v in file_values.items():
            if code not in current:
                continue
            if not _blank(current[code][f]):
                stats[f'{f}: already filled in DB (kept)'] += 1
            elif len(v) > MAX_LEN:
                stats[f'{f}: longer than {MAX_LEN} characters (skipped)'] += 1
                issues.append(f'{code} {f}: {len(v)} characters, max {MAX_LEN} - skipped')
            else:
                changes[(code, f)] = v
                stats[f'{f}: will be filled'] += 1
        return changes, stats, issues, current

    # ------------------------------------------------------------------ main
    def handle(self, *args, **opts):
        if opts['restore']:
            return self.restore(opts['restore'])
        if not opts['source']:
            raise CommandError('Give a source file, or --restore <backup.csv>')
        if not os.path.exists(opts['source']):
            raise CommandError(f'File not found: {opts["source"]}')

        rows, fields = read_rows(opts['source'], opts.get('sheet'))
        changes, stats, issues, current = self.build_plan(rows, fields)

        self.stdout.write(f'Source: {opts["source"]}  ({len(rows)} data rows, text columns: {", ".join(fields)})')
        for k in sorted(stats):
            self.stdout.write(f'  {k}: {stats[k]}')
        items = sorted({c for c, _ in changes})
        self.stdout.write(f'  => {len(changes)} field values to fill on {len(items)} items')
        for msg in issues[:opts['preview']]:
            self.stdout.write(f'  ! {msg}')
        for (code, f) in sorted(changes)[:opts['preview']]:
            v = changes[(code, f)].replace('\n', ' ')
            self.stdout.write(f'  + {code} {f}: {v[:80]}{"..." if len(v) > 80 else ""}')

        if opts['dry_run']:
            self.stdout.write(self.style.WARNING('Dry run: nothing written.'))
            return
        if not changes:
            self.stdout.write('Nothing to fill.')
            return

        backup_dir = os.path.join(settings.BASE_DIR, 'backups')
        os.makedirs(backup_dir, exist_ok=True)
        path = os.path.join(backup_dir, f'item_texts_{datetime.now():%Y%m%d_%H%M%S}.csv')
        with open(path, 'w', newline='', encoding='utf-8') as fh:
            w = csv.writer(fh)
            w.writerow(['material_code', 'field', 'old_is_null', 'old_value', 'new_value'])
            for (code, f), v in sorted(changes.items()):
                old = current[code][f]
                w.writerow([code, f, '1' if old is None else '0', old or '', v])

        filled = 0
        with transaction.atomic():
            for i in range(0, len(items), 1000):
                objs = list(ItemSource.objects.select_for_update().filter(material_code__in=items[i:i + 1000]))
                touched = set()
                for obj in objs:
                    for f in fields:
                        v = changes.get((obj.material_code, f))
                        if v is not None and _blank(getattr(obj, f)):  # re-check: never overwrite
                            setattr(obj, f, v)
                            touched.add(f)
                            filled += 1
                if touched:
                    ItemSource.objects.bulk_update(objs, list(touched), batch_size=500)
        self.stdout.write(self.style.SUCCESS(f'Filled {filled} field values on {len(items)} items. Backup: {path}'))

    def restore(self, path):
        with open(path, newline='', encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
        restored = skipped = 0
        with transaction.atomic():
            for r in rows:
                f = r['field']
                if f not in TEXT_FIELDS:
                    continue
                old = None if r['old_is_null'] == '1' else r['old_value']
                # only where the field still holds the value this loader wrote
                n = ItemSource.objects.filter(material_code=r['material_code'], **{f: r['new_value']}).update(**{f: old})
                restored += n
                skipped += 1 - n
        self.stdout.write(self.style.SUCCESS(
            f'Restored {restored} of {len(rows)} values from {path}' + (f' ({skipped} changed since, kept)' if skipped else '')))
