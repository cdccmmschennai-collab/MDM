"""Tests for the Value Master 1 Status column (Used / Not Used in Classification Value)."""
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.models import (AttributeMaster, ClassificationMaster, ClassificationValue, ClassificationValueAttribute,
                            DisciplineMaster, ItemSource, MaterialGroup, NounMaster, UomMaster, ValueMaster)
from library.views import ValueMaster1ViewSet, ValueMasterViewSet

ADMIN = SimpleNamespace(id=1, is_authenticated=True, is_superuser=True, role=None, role_id=None)
PAGE = {'page': 1, 'page_size': 15}


class ValueMaster1StatusTests(TestCase):
    def setUp(self):
        self.steel = ValueMaster.objects.create(item_value_description='STEEL', item_value_abbreviation='STL')
        self.brass = ValueMaster.objects.create(item_value_description='BRASS', item_value_abbreviation='BRS')
        noun = NounMaster.objects.create(noun_name='VALVE')
        template = ClassificationMaster.objects.create(template_id=1001, noun=noun)
        item = ItemSource.objects.create(
            material_code='5001', short_desc='VALVE', classification_template=template,
            uom=UomMaster.objects.create(uom_code='EA', uom_description='EACH'),
            discipline=DisciplineMaster.objects.create(discipline='MECHANICAL'),
            material_group=MaterialGroup.objects.create(material_group_id='MG1', material_desc='VALVES'))
        record = ClassificationValue.objects.create(template_id=1001, noun=noun, item_code=item)
        for n, name in enumerate(('BODY', 'STEM', 'SEAT'), start=1):   # STEEL used twice, SEAT has no value
            ClassificationValueAttribute.objects.create(
                template=record, attribute=AttributeMaster.objects.create(attribute_value=name),
                value=self.steel if n < 3 else None, sequence_number=n)

    def call(self, request, actions, viewset=ValueMaster1ViewSet, **kwargs):
        force_authenticate(request, user=ADMIN)
        return viewset.as_view(actions)(request, **kwargs)

    def page(self, viewset=ValueMaster1ViewSet, **params):
        return self.call(APIRequestFactory().get('/', {**PAGE, **params}), {'get': 'list'}, viewset).data

    def statuses(self, **params):
        return [(r['item_value_description'], r['usage_status']) for r in self.page(**params)['results']]

    def test_used_once_per_value_and_not_used(self):
        self.assertEqual(self.statuses(), [('BRASS', 'Not Used'), ('STEEL', 'Used')])
        self.assertEqual(self.page()['count'], 2)

    def test_unpaged_list_has_the_same_status(self):
        rows = self.call(APIRequestFactory().get('/'), {'get': 'list'}).data
        self.assertEqual([(r['item_value_description'], r['usage_status']) for r in rows], self.statuses())

    def test_status_does_not_add_a_query_per_row(self):
        with self.assertNumQueries(3):   # count, page, used values
            self.page()

    def test_search_keeps_status(self):
        self.assertEqual(self.statuses(search='stl'), [('STEEL', 'Used')])

    def test_status_follows_classification_value(self):
        ClassificationValue.objects.all().delete()
        self.assertIn(('STEEL', 'Not Used'), self.statuses())

    def test_create_and_update_ignore_a_sent_status(self):
        body = {'item_value_description': 'COPPER', 'item_value_abbreviation': 'COP', 'usage_status': 'Used'}
        created = self.call(APIRequestFactory().post('/', body, format='json'), {'post': 'create'})
        self.assertEqual((created.status_code, created.data['usage_status']), (201, 'Not Used'))
        body = {'item_value_description': 'STEEL', 'item_value_abbreviation': 'ST', 'usage_status': 'Not Used'}
        updated = self.call(APIRequestFactory().put('/', body, format='json'), {'put': 'update'}, pk=self.steel.pk)
        self.assertEqual((updated.status_code, updated.data['usage_status']), (200, 'Used'))

    def test_value_master_response_is_unchanged(self):
        self.assertNotIn('usage_status', self.page(ValueMasterViewSet)['results'][0])
