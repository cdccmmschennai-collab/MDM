"""Tests for the Manufacturer Details 1 Status column (Used / Not Used in Manufacturer Reference)."""
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.models import (DisciplineMaster, ItemSource, ManufacturerDetails, ManufacturerReferenceDetails,
                            MaterialGroup, UomMaster)
from library.views import ManufacturerDetails1ViewSet, ManufacturerDetailsViewSet

ADMIN = SimpleNamespace(id=1, is_authenticated=True, is_superuser=True, role=None, role_id=None)


class ManufacturerDetails1StatusTests(TestCase):
    def setUp(self):
        self.skf = ManufacturerDetails.objects.create(manufacturer_code='100', manufacturer_name='SKF')
        self.acme = ManufacturerDetails.objects.create(manufacturer_code='200', manufacturer_name='ACME')
        item = ItemSource.objects.create(
            material_code='5001', short_desc='BEARING',
            uom=UomMaster.objects.create(uom_code='EA', uom_description='EACH'),
            discipline=DisciplineMaster.objects.create(discipline='MECHANICAL'),
            material_group=MaterialGroup.objects.create(material_group_id='MG1', material_desc='BEARINGS'))
        for part in ('6205', '6206'):   # SKF is in two references, ACME in none
            ManufacturerReferenceDetails.objects.create(material_number=item, manufacturer=self.skf,
                                                        manufacturer_part_number=part)

    def call(self, request, actions, viewset=ManufacturerDetails1ViewSet, **kwargs):
        force_authenticate(request, user=ADMIN)
        return viewset.as_view(actions)(request, **kwargs)

    def rows(self, viewset=ManufacturerDetails1ViewSet):
        return self.call(APIRequestFactory().get('/'), {'get': 'list'}, viewset).data

    def statuses(self):
        return [(r['manufacturer_name'], r['usage_status']) for r in self.rows()]

    def test_list_shows_used_once_and_hides_not_used(self):
        self.assertEqual(self.statuses(), [('SKF', 'Used')])   # ACME (Not Used) is not listed

    def test_status_follows_manufacturer_reference(self):
        ManufacturerReferenceDetails.objects.filter(manufacturer_part_number='6205').delete()
        self.assertIn(('SKF', 'Used'), self.statuses())   # still in the other reference
        ManufacturerReferenceDetails.objects.all().delete()
        self.assertEqual(self.statuses(), [])   # now Not Used: hidden

    def test_not_used_record_can_still_be_opened_and_edited(self):
        got = self.call(APIRequestFactory().get('/'), {'get': 'retrieve'}, pk=self.acme.pk)
        self.assertEqual((got.status_code, got.data['usage_status']), (200, 'Not Used'))
        body = {'manufacturer_code': '200', 'manufacturer_name': 'ACME LTD'}
        updated = self.call(APIRequestFactory().put('/', body, format='json'), {'put': 'update'}, pk=self.acme.pk)
        self.assertEqual(updated.status_code, 200)

    def test_manufacturer_details_still_lists_every_record(self):
        names = [r['manufacturer_name'] for r in self.rows(ManufacturerDetailsViewSet)]
        self.assertEqual(names, ['ACME', 'SKF'])

    def test_create_and_update_ignore_a_sent_status(self):
        body = {'manufacturer_code': '300', 'manufacturer_name': 'NEWCO', 'usage_status': 'Used'}
        created = self.call(APIRequestFactory().post('/', body, format='json'), {'post': 'create'})
        self.assertEqual((created.status_code, created.data['usage_status']), (201, 'Not Used'))
        body = {'manufacturer_code': '100', 'manufacturer_name': 'SKF GROUP', 'usage_status': 'Not Used'}
        updated = self.call(APIRequestFactory().put('/', body, format='json'), {'put': 'update'}, pk=self.skf.pk)
        self.assertEqual((updated.status_code, updated.data['usage_status']), (200, 'Used'))

    def test_delete_is_still_protected(self):
        for record, code in ((self.skf, 400), (self.acme, 204)):
            response = self.call(APIRequestFactory().delete('/'), {'delete': 'destroy'}, pk=record.pk)
            self.assertEqual(response.status_code, code)

    def test_manufacturer_details_response_is_unchanged(self):
        self.assertNotIn('usage_status', self.rows(ManufacturerDetailsViewSet)[0])
