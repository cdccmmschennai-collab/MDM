"""Tests for the Report screen builds (library/report.py): results, and when a kept report is reused."""
import shutil
import tempfile
from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from core.models import User
from library import report
from library.models import (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue,
    ClassificationValueAttribute, DisciplineMaster, ItemMaster, ItemMasterAttribute, ItemSource,
    ManufacturerDetails, ManufacturerReferenceDetails, MaterialGroup, NounMaster, UomMaster, ValueMaster,
)


class ReportTestCase(TestCase):
    """Class 1001 has TYPE (mandatory), SIZE and ADDITIONAL INFORMATION-1 (mandatory, always excluded)."""

    def setUp(self):
        media = tempfile.mkdtemp()   # published reports go here, never to the real media folder
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        settings = self.settings(MEDIA_ROOT=media)
        settings.enable()
        self.addCleanup(settings.disable)
        self.type, self.size, self.info, self.other = (
            AttributeMaster.objects.create(attribute_value=v)
            for v in ('TYPE', 'SIZE', 'ADDITIONAL INFORMATION-1', 'NOT IN MATRIX'))
        self.uom = UomMaster.objects.create(uom_code='EA')
        self.mech, self.elec = (DisciplineMaster.objects.create(discipline=d) for d in ('MECH', 'ELEC'))
        self.group = MaterialGroup.objects.create(material_group_id='G1')
        self.template = ClassificationMaster.objects.create(
            template_id=1001, noun=NounMaster.objects.create(noun_name='GASKET'))
        for n, (attribute, mandatory) in enumerate(((self.type, True), (self.size, False), (self.info, True)), 1):
            ClassificationMasterAttribute.objects.create(
                template=self.template, attribute=attribute, sequence_number=n, mandatory=mandatory)
        self.body, self.inch, self.dash = (self.value(v) for v in ('BODY', '1IN', '---'))

    def value(self, text, abbreviation=None):
        return ValueMaster.objects.create(item_value_description=text, item_value_abbreviation=abbreviation or text)

    def source(self, code, discipline=None, template=None):
        return ItemSource.objects.get_or_create(material_code=code, defaults=dict(
            short_desc=code, uom=self.uom, discipline=discipline or self.mech, material_group=self.group,
            company_code='C1', classification_template=template))[0]

    def add(self, model, record, attrs):
        for n, (attribute, value) in enumerate(attrs, 1):
            model.objects.create(template=record, attribute=attribute, value=value, sequence_number=n)
        return record

    def existing(self, code, *attrs, discipline=None):
        return self.add(ClassificationValueAttribute, ClassificationValue.objects.create(
            template=self.template, noun=self.template.noun, item_code=self.source(code, discipline)), attrs)

    def enriched(self, code, *attrs):
        return self.add(ItemMasterAttribute, ItemMaster.objects.create(
            template=self.template, noun=self.template.noun, item_code=self.source(code), short_desc=code,
            uom=self.uom, discipline=self.mech, material_group=self.group, company_code='C1'), attrs)

    def items(self, data, *keys):
        return {i['material_code']: tuple(i[k] for k in keys) for i in data['items']}


class ReportResultTests(ReportTestCase):
    """refresh=True: build from the database."""

    def setUp(self):
        super().setUp()
        self.existing('M1', (self.type, self.body), (self.size, self.inch))                 # complete
        self.existing('M2', (self.type, self.dash), (self.info, self.body), (self.other, self.body))
        self.existing('M3', (self.type, self.dash), (self.size, None), discipline=self.elec)
        self.enriched('M3', (self.type, self.body))                                         # Enriched wins
        self.source('M4', template=self.template)                                           # not classified

    def test_mandatory(self):
        data = report.build_incomplete_report(refresh=True)
        self.assertEqual(self.items(data, 'basis', 'mandatory_completed', 'missing_count'),
                         {'M2': ('Existing', 0, 1), 'M4': ('Not classified', 0, 1)})
        self.assertEqual([i['material_code'] for i in data['items']], ['M2', 'M4'])
        self.assertEqual([(s['discipline'], s['total_items'], s['items'], s['complete_items']) for s in data['summary']],
                         [('ELEC', 1, 0, 1), ('MECH', 3, 2, 1)])
        self.assertEqual((data['total']['mandatory_required'], data['total']['mandatory_completed']), (4, 2))

    def test_class_completion(self):
        data = report.build_class_completion(refresh=True)
        self.assertEqual(self.items(data, 'basis', 'required', 'completed', 'incomplete'), {
            'M2': ('Existing', 2, 0, 2), 'M3': ('Enriched', 2, 1, 1), 'M4': ('Not classified', 2, 0, 2)})
        c = data['classifications'][0]
        self.assertEqual((c['items'], c['required'], c['filled'], c['remaining'], c['complete_items']), (4, 8, 3, 5, 1))

    def test_placeholder(self):
        data = report.build_placeholder_report(refresh=True)
        self.assertEqual(self.items(data, 'checked', 'valid', 'placeholders', 'mandatory_placeholders'),
                         {'M2': (1, 0, 1, 1)})
        self.assertEqual((data['summary_total']['checked'], data['summary_total']['valid']), (4, 3))

    def test_attribute_duplicate(self):
        same_text = self.value(' body ', 'B2')      # same text as BODY under another id
        self.existing('M5', (self.type, same_text), (self.info, self.inch), (self.size, self.dash))
        self.existing('M6', (self.type, self.inch), (self.size, self.body))     # values swapped: not a duplicate
        data = report.build_attribute_duplicate_report(refresh=True)
        self.assertEqual(self.items(data, 'group_id', 'basis', 'attribute_values', 'attribute_text'), {
            'M3': ('ATT-00001', 'Enriched', 1, 'TYPE: BODY'), 'M5': ('ATT-00001', 'Existing', 1, 'TYPE: BODY')})
        self.assertEqual((data['summary_total']['total_items'], data['summary_total']['redundant_items']), (6, 1))

    def test_same_text_twice_on_one_attribute_counts_once(self):
        same_text = self.value('body', 'B2')
        self.existing('M5', (self.type, self.body), (self.type, same_text))
        data = report.build_attribute_duplicate_report(refresh=True)
        self.assertEqual(self.items(data, 'attribute_values'), {'M3': (1,), 'M5': (1,)})
        self.assertNotIn('M5', self.items(report.build_incomplete_report(refresh=True), 'basis'))

    def test_part_number_duplicate(self):
        maker = ManufacturerDetails.objects.create(manufacturer_name='ACME')
        for code, part in (('M1', 'AB-12'), ('M4', 'ab 12'), ('M2', 'XY')):
            ManufacturerReferenceDetails.objects.create(
                material_number=self.source(code), manufacturer=maker, manufacturer_part_number=part)
        data = report.build_exact_duplicate_report(refresh=True)
        self.assertEqual(self.items(data, 'group_id', 'basis', 'template_id', 'attribute_values'), {
            'M1': ('DUP-00001', 'Existing', 1001, 2), 'M4': ('DUP-00001', 'Not classified', 1001, 0)})
        self.assertEqual((data['summary_total']['total_items'], data['summary_total']['unique_items']), (4, 2))

    def test_all_report_endpoints_answer(self):
        client = APIClient()
        client.force_authenticate(User.objects.create_superuser('admin1', password='x'))
        for path in ('', 'class-completion/', 'placeholder/', 'source-gap/', 'exact-duplicate/',
                     'attribute-duplicate/', 'value-addition/'):
            with self.subTest(path=path):
                r = client.get(f'/api/report/{path}', {'refresh': '1', 'page_size': 2})
                self.assertEqual(r.status_code, 200)
                self.assertLessEqual({'summary', 'total', 'count', 'results'}, set(r.data))


class ReportReuseTests(ReportTestCase):
    """When a kept report / shared step is reused. _data_version is faked: a test's changes are never committed."""

    def setUp(self):
        super().setUp()
        self.version = 1
        patcher = mock.patch.object(report, '_data_version', lambda models: self.version)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.builds = []
        self.build = report._cached_report(ItemSource)(lambda refresh: self.builds.append(refresh) or len(self.builds))

    def expire(self):
        patcher = mock.patch.object(report, 'REPORT_CACHE_SECONDS', -1)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_kept_while_fresh(self):
        self.build()
        self.version = 2
        self.assertEqual(self.build(), 1)

    def test_expired_is_rebuilt_only_if_data_changed(self):
        self.build()
        self.expire()
        self.assertEqual(self.build(), 1)
        self.version = 2
        self.assertEqual(self.build(), 2)
        self.assertEqual(self.build(), 2)

    def test_expired_is_rebuilt_if_changes_are_unknown(self):
        self.version = None
        self.build()
        self.expire()
        self.assertEqual(self.build(), 2)

    def test_refresh_always_rebuilds(self):
        self.build()
        self.assertEqual(self.build(refresh=True), 2)
        self.assertEqual(self.builds, [False, True])

    def test_shared_step(self):
        calls = []
        step = report._shared_part(ItemSource)(lambda *args: calls.append(args) or len(calls))
        self.assertEqual([step(1), step(1)], [1, 1])
        self.assertEqual(step(2), 2)                    # other arguments
        self.version = 2
        self.assertEqual(step(2), 3)                    # data changed
        self.assertEqual(step(2, refresh=True), 4)      # Refresh
        self.version = None
        self.assertEqual([step(2), step(2)], [5, 6])    # changes unknown

    def test_refresh_reads_existing_records_again(self):
        record = self.existing('M1', (self.type, self.body))
        self.assertEqual(report.build_incomplete_report(refresh=True)['items'], [])
        record.attributes.update(value=self.dash)
        self.assertEqual(len(report.build_incomplete_report(refresh=True)['items']), 1)

    def test_completing_a_material_does_not_recount(self):
        record = self.existing('M1', (self.type, self.body))
        before = report._existing_record_templates()
        ClassificationValue.objects.filter(pk=record.pk).update(isCompleted=True)
        self.assertEqual(report._existing_record_templates(), before)
        self.existing('M2')
        self.assertNotEqual(report._existing_record_templates(), before)


class SharedReportTests(ReportTestCase):
    """The Admin's build is published; other users get that copy without a rebuild."""

    def setUp(self):
        super().setUp()
        from core.models import Role
        self.admin = User.objects.create_superuser('admin1', password='x')
        role = Role.objects.create(name='Shared Report Tester', is_admin=False)
        self.user = User.objects.create_user('user1', password='x')
        self.user.role = role
        self.user.save()
        self.builds = []
        self.build = report._cached_report(ItemSource)(
            lambda refresh: self.builds.append(refresh) or {'n': len(self.builds)})
        self.build.__name__ = f'test_build_{id(self)}'

    def test_other_user_gets_admin_copy_without_rebuild(self):
        data, generated_at, can_refresh = report.get_report(self.build, self.admin, refresh=True)
        self.assertEqual((data, can_refresh), ({'n': 1}, True))
        report._snapshot_memory.clear()   # as another server process: read from the file
        self.assertEqual(report.get_report(self.build, self.user, refresh=True), ({'n': 1}, generated_at, False))
        self.assertEqual(self.builds, [True])   # refresh ignored for other users

    def test_admin_refresh_publishes_again(self):
        report.get_report(self.build, self.admin, refresh=True)
        report.get_report(self.build, self.admin, refresh=True)
        self.assertEqual(report.get_report(self.build, self.user)[0], {'n': 2})

    def test_published_once_per_build(self):
        with mock.patch.object(report, 'publish_report', wraps=report.publish_report) as publish:
            report.get_report(self.build, self.admin, refresh=True)
            report.get_report(self.build, self.admin)   # paging: same build
        self.assertEqual(publish.call_count, 1)

    def test_before_admin_generated_falls_back_to_kept_report(self):
        data, _, can_refresh = report.get_report(self.build, self.user, refresh=True)
        self.assertEqual((data, can_refresh, self.builds), ({'n': 1}, False, [False]))
        self.assertIsNone(report.load_published(self.build.__name__))   # only the Admin publishes

    def test_endpoint_flags(self):
        client = APIClient()
        client.force_authenticate(self.admin)
        r = client.get('/api/report/', {'refresh': '1'})
        self.assertTrue(r.data['can_refresh'])
        self.assertIsNotNone(r.data['generated_at'])


class DataVersionTests(TestCase):
    def test_known_for_every_report_table(self):
        self.assertIsNotNone(report._data_version(report.MATRIX_REPORT_TABLES))
