"""
Tests for the fill_item_texts management command.
They run in Django's separate, temporary test database (created and destroyed by the test runner),
never against the real database.
"""
import csv
import glob
import io
import os
import tempfile

from django.core.management import call_command
from django.test import TestCase, override_settings
from openpyxl import Workbook

from library.models import DisciplineMaster, ItemSource, MaterialGroup, UomMaster


class FillItemTextsTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        uom = UomMaster.objects.create(uom_code='EA', uom_description='Each')
        disc = DisciplineMaster.objects.create(discipline='Mech')
        mg = MaterialGroup.objects.create(material_group_id='MG1', material_desc='Group 1')
        common = dict(uom=uom, discipline=disc, material_group=mg, company_code='AON', short_desc='PIPE')
        # A: all texts NULL; B: PO text already filled, basic blank string; C: not in the file
        ItemSource.objects.create(material_code='120001062900', **common)
        ItemSource.objects.create(material_code='120001062901', basic_text='', po_text='EXISTING PO', **common)
        ItemSource.objects.create(material_code='120001062902', **common)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _xlsx(self, rows, header=('Material Code', 'Short Desc', 'Basic Text', 'Internal Comments',
                                   'Inspection Text', 'Po Text')):
        path = os.path.join(self.tmp.name, 'source.xlsx')
        wb = Workbook()
        ws = wb.active
        ws.append(list(header))
        for r in rows:
            ws.append(list(r))
        wb.save(path)
        return path

    def _run(self, *args):
        out = io.StringIO()
        with override_settings(BASE_DIR=self.tmp.name):
            call_command('fill_item_texts', *args, stdout=out)
        return out.getvalue()

    def _texts(self, code):
        return ItemSource.objects.filter(material_code=code).values(
            'basic_text', 'internal_comments', 'inspection_text', 'po_text').get()

    def test_dry_run_writes_nothing(self):
        path = self._xlsx([(120001062900.0, 'PIPE', 'B', 'I', 'S', 'P')])
        out = self._run(path, '--dry-run')
        self.assertIn('4 field values to fill on 1 items', out)
        self.assertIn('Dry run: nothing written', out)
        self.assertEqual(self._texts('120001062900'),
                         {'basic_text': None, 'internal_comments': None, 'inspection_text': None, 'po_text': None})
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, 'backups')))

    def test_fills_only_empty_never_overwrites_and_backs_up(self):
        path = self._xlsx([
            (120001062900.0, 'PIPE', 'BASIC A', 'INTERNAL A', 'INSPECTION A', 'PO A'),  # Excel number code
            (' 1200-0106-2901 ', 'PIPE', 'BASIC B', None, '', 'NEW PO B'),             # messy code text
            ('999999999999', 'X', 'BASIC X', None, None, None),                         # unknown code
        ])
        out = self._run(path)
        self.assertEqual(self._texts('120001062900'),
                         {'basic_text': 'BASIC A', 'internal_comments': 'INTERNAL A',
                          'inspection_text': 'INSPECTION A', 'po_text': 'PO A'})
        b = self._texts('120001062901')
        self.assertEqual(b['basic_text'], 'BASIC B')        # blank string -> filled
        self.assertEqual(b['po_text'], 'EXISTING PO')       # existing value kept, never overwritten
        self.assertIsNone(b['internal_comments'])           # empty in file -> untouched
        self.assertEqual(self._texts('120001062902')['basic_text'], None)  # not in file -> untouched
        self.assertIn('material codes not found in Item Source: 1', out)
        self.assertIn('po_text: already filled in DB (kept): 1', out)
        backups = glob.glob(os.path.join(self.tmp.name, 'backups', 'item_texts_*.csv'))
        self.assertEqual(len(backups), 1)
        with open(backups[0], newline='', encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 5)  # 4 for A + basic_text for B
        self.assertTrue(all(r['new_value'] for r in rows))

    def test_restore_reverts_and_keeps_later_edits(self):
        path = self._xlsx([(120001062900, 'PIPE', 'BASIC A', 'INTERNAL A', None, 'PO A'),
                           ('120001062901', 'PIPE', 'BASIC B', None, None, None)])
        self._run(path)
        # a user edits one filled value afterwards -> restore must keep that edit
        ItemSource.objects.filter(material_code='120001062900').update(po_text='EDITED BY USER')
        backup = glob.glob(os.path.join(self.tmp.name, 'backups', 'item_texts_*.csv'))[0]
        out = self._run('--restore', backup)
        a, b = self._texts('120001062900'), self._texts('120001062901')
        self.assertIsNone(a['basic_text'])                  # NULL restored as NULL
        self.assertIsNone(a['internal_comments'])
        self.assertEqual(a['po_text'], 'EDITED BY USER')    # later edit kept
        self.assertEqual(b['basic_text'], '')               # blank string restored as blank string
        self.assertEqual(b['po_text'], 'EXISTING PO')
        self.assertIn('Restored 3 of 4', out)

    def test_conflicting_duplicates_and_too_long_are_skipped(self):
        path = self._xlsx([
            ('120001062900', 'PIPE', 'ONE', None, None, 'X' * 4001),
            ('120001062900', 'PIPE', 'TWO', None, None, None),
        ])
        out = self._run(path)
        self.assertIn('basic_text: conflicting values in file (skipped): 1', out)
        self.assertIn('po_text: longer than 4000 characters (skipped): 1', out)
        self.assertIn('Nothing to fill', out)
        self.assertEqual(self._texts('120001062900')['basic_text'], None)

    def test_csv_export_format_is_accepted(self):
        path = os.path.join(self.tmp.name, 'item_source.csv')
        with open(path, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh)
            w.writerow(['Id', 'Material Code', 'Short Desc', 'Basic Text', 'Internal Comments', 'Inspection Text', 'Po Text'])
            w.writerow(['1', '120001062902', 'PIPE', 'LINE 1\nLINE 2', '', '', ''])
        self._run(path)
        self.assertEqual(self._texts('120001062902')['basic_text'], 'LINE 1\nLINE 2')
