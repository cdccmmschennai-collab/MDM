"""
Clear a placeholder value from the source (Existing) classification attributes.

Some Classification Value upload files used a value ID as a placeholder in cells that should
have been empty (the upload used to reject empty value cells). Those attributes then show that
value (e.g. "= ?0.5%") instead of being empty. This command sets them back to empty (NULL).

Scope: only mdm ClassificationValueAttribute rows (source / Existing data).
Enriched data (ItemMasterAttribute) and the ValueMaster record are never changed.

    python manage.py clear_placeholder_value --value-id 4145 --dry-run
    python manage.py clear_placeholder_value --value-id 4145
    python manage.py clear_placeholder_value --restore <backup.csv>     # undo
"""
import csv
import os
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from library.models import ClassificationValueAttribute, ValueMaster


class Command(BaseCommand):
    help = "Set a placeholder value back to empty on source classification attributes (with backup)."

    def add_arguments(self, parser):
        parser.add_argument('--value-id', type=int, help='ValueMaster id used as the placeholder')
        parser.add_argument('--dry-run', action='store_true', help='Only report what would change')
        parser.add_argument('--restore', help='Backup CSV written by an earlier run: put the values back')

    def handle(self, *args, **opts):
        if opts['restore']:
            return self.restore(opts['restore'])

        value_id = opts['value_id']
        if not value_id:
            raise CommandError('--value-id is required')
        value = ValueMaster.objects.filter(id=value_id).first()
        if not value:
            raise CommandError(f'ValueMaster {value_id} not found')

        qs = ClassificationValueAttribute.objects.filter(value_id=value_id)
        total = qs.count()
        self.stdout.write(f'Value {value_id} {value.item_value_description!r}: {total} source attribute rows')
        if opts['dry_run'] or not total:
            return

        backup_dir = os.path.join(settings.BASE_DIR, 'backups')
        os.makedirs(backup_dir, exist_ok=True)
        path = os.path.join(backup_dir, f'cleared_value_{value_id}_{datetime.now():%Y%m%d_%H%M%S}.csv')
        rows = list(qs.values_list('id', 'template_id', 'attribute_id', 'value_id'))
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['id', 'template_id', 'attribute_id', 'value_id'])
            w.writerows(rows)

        with transaction.atomic():
            updated = ClassificationValueAttribute.objects.filter(id__in=[r[0] for r in rows]).update(value=None)
        self.stdout.write(self.style.SUCCESS(f'Cleared {updated} rows. Backup: {path}'))

    def restore(self, path):
        with open(path, newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
        restored = 0
        with transaction.atomic():
            for value_id in {r['value_id'] for r in rows}:
                ids = [int(r['id']) for r in rows if r['value_id'] == value_id]
                # only rows that are still empty, so later user edits are not overwritten
                restored += ClassificationValueAttribute.objects.filter(
                    id__in=ids, value__isnull=True).update(value_id=int(value_id))
        self.stdout.write(self.style.SUCCESS(f'Restored {restored} of {len(rows)} rows from {path}'))
