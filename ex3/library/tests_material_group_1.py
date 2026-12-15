"""Tests for the Material Group 1 Status column (Used / Not Used in Item Source)."""
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.models import DisciplineMaster, ItemSource, MaterialGroup, UomMaster
from library.views import MaterialGroup1ViewSet, MaterialGroupViewSet

ADMIN = SimpleNamespace(id=1, is_authenticated=True, is_superuser=True, role=None, role_id=None)


class MaterialGroup1StatusTests(TestCase):
    def setUp(self):
        self.valves = MaterialGroup.objects.create(material_group_id='MG1', material_desc='VALVES')
        MaterialGroup.objects.create(material_group_id='MG2', material_desc='SPARES')   # in no item
        uom = UomMaster.objects.create(uom_code='EA', uom_description='EACH')
        discipline = DisciplineMaster.objects.create(discipline='MECHANICAL')
        for code in ('5001', '5002'):
            ItemSource.objects.create(material_code=code, short_desc='VALVE', uom=uom, discipline=discipline,
                                      material_group=self.valves)

    def call(self, request, actions, viewset=MaterialGroup1ViewSet, **kwargs):
        force_authenticate(request, user=ADMIN)
        return viewset.as_view(actions)(request, **kwargs)

    def rows(self, viewset=MaterialGroup1ViewSet):
        return self.call(APIRequestFactory().get('/'), {'get': 'list'}, viewset).data

    def statuses(self):
        return [(r['material_group_id'], r['usage_status']) for r in self.rows()]

    def test_used_once_per_group_and_not_used(self):
        self.assertEqual(self.statuses(), [('MG1', 'Used'), ('MG2', 'Not Used')])

    def test_status_follows_item_source(self):
        ItemSource.objects.filter(material_code='5001').delete()
        self.assertIn(('MG1', 'Used'), self.statuses())   # still in the other item
        ItemSource.objects.all().delete()
        self.assertIn(('MG1', 'Not Used'), self.statuses())

    def test_create_and_update_ignore_a_sent_status(self):
        body = {'material_group_id': 'MG3', 'material_desc': 'PUMPS', 'usage_status': 'Used'}
        created = self.call(APIRequestFactory().post('/', body, format='json'), {'post': 'create'})
        self.assertEqual((created.status_code, created.data['usage_status']), (201, 'Not Used'))
        body = {'material_group_id': 'MG1', 'material_desc': 'ALL VALVES', 'usage_status': 'Not Used'}
        updated = self.call(APIRequestFactory().put('/', body, format='json'), {'put': 'update'}, pk=self.valves.pk)
        self.assertEqual((updated.status_code, updated.data['usage_status']), (200, 'Used'))

    def test_material_group_response_is_unchanged(self):
        self.assertNotIn('usage_status', self.rows(MaterialGroupViewSet)[0])
