"""Tests for the Attribute Master 1 Status column (Used / Not Used in Classification Master)."""
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.models import AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, NounMaster
from library.views import AttributeMaster1ViewSet, AttributeMasterViewSet

ADMIN = SimpleNamespace(id=1, is_authenticated=True, is_superuser=True, role=None, role_id=None)


class AttributeMaster1StatusTests(TestCase):
    def setUp(self):
        self.size = AttributeMaster.objects.create(attribute_value='SIZE')
        self.colour = AttributeMaster.objects.create(attribute_value='COLOUR')
        self.templates = [
            ClassificationMaster.objects.create(template_id=n, noun=NounMaster.objects.create(noun_name=name))
            for n, name in ((1001, 'VALVE'), (1002, 'BEARING'))]
        for template in self.templates:   # SIZE is in both templates, COLOUR in none
            ClassificationMasterAttribute.objects.create(template=template, attribute=self.size, sequence_number=1)

    def call(self, request, actions, viewset=AttributeMaster1ViewSet, **kwargs):
        force_authenticate(request, user=ADMIN)
        return viewset.as_view(actions)(request, **kwargs)

    def rows(self, viewset=AttributeMaster1ViewSet):
        return self.call(APIRequestFactory().get('/'), {'get': 'list'}, viewset).data

    def statuses(self):
        return [(r['attribute_value'], r['usage_status']) for r in self.rows()]

    def test_used_once_per_attribute_and_not_used(self):
        self.assertEqual(self.statuses(), [('COLOUR', 'Not Used'), ('SIZE', 'Used')])

    def test_status_follows_classification_master(self):
        self.templates[0].attributes.all().delete()
        self.assertIn(('SIZE', 'Used'), self.statuses())   # still in the other template
        self.templates[1].attributes.all().delete()
        self.assertIn(('SIZE', 'Not Used'), self.statuses())

    def test_create_and_update_ignore_a_sent_status(self):
        body = {'attribute_value': 'LENGTH', 'usage_status': 'Used'}
        created = self.call(APIRequestFactory().post('/', body, format='json'), {'post': 'create'})
        self.assertEqual((created.status_code, created.data['usage_status']), (201, 'Not Used'))
        body = {'attribute_value': 'NOMINAL SIZE', 'usage_status': 'Not Used'}
        updated = self.call(APIRequestFactory().put('/', body, format='json'), {'put': 'update'}, pk=self.size.pk)
        self.assertEqual((updated.status_code, updated.data['usage_status']), (200, 'Used'))

    def test_attribute_master_response_is_unchanged(self):
        self.assertNotIn('usage_status', self.rows(AttributeMasterViewSet)[0])
