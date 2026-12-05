"""Tests for the Class table (library/services/class_master.py) and the class-dropdown API."""
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.models import ClassificationMaster, ClassMaster, ModifierMaster, NounMaster
from library.services.class_master import build_class_name, combo_key, sync_classes
from library.views import ClassDropdownAPIView


class ClassNameTests(SimpleTestCase):
    def test_noun_and_modifiers_joined_empty_skipped(self):
        self.assertEqual(build_class_name('BREAKER', 'CIRCUIT', None, None), 'BREAKER CIRCUIT')
        self.assertEqual(build_class_name('VALVE', 'BALL', 'FLANGED', 'API'), 'VALVE BALL FLANGED API')
        self.assertEqual(build_class_name('BEARING', None, '--', ''), 'BEARING')
        self.assertEqual(build_class_name('CAMSHAFT', '---', ' - ', '—'), 'CAMSHAFT')

    def test_combo_key_treats_empty_modifier_as_zero(self):
        self.assertEqual(combo_key(5, 7, None, None), '5|7|0|0')
        self.assertNotEqual(combo_key(5, 7, None, None), combo_key(5, None, 7, None))


class SyncClassesTests(TestCase):
    def setUp(self):
        self.breaker = NounMaster.objects.create(noun_name='BREAKER')
        self.valve = NounMaster.objects.create(noun_name='VALVE')
        self.circuit = ModifierMaster.objects.create(modifier_name='CIRCUIT')
        self.ball = ModifierMaster.objects.create(modifier_name='BALL')
        ClassificationMaster.objects.create(template_id=1001, noun=self.breaker, modifier1=self.circuit)
        ClassificationMaster.objects.create(template_id=1002, noun=self.valve, modifier1=self.ball)

    def test_fills_from_templates_without_duplicates(self):
        sync_classes()
        sync_classes()   # second run adds nothing
        self.assertEqual(ClassMaster.objects.count(), 2)
        self.assertEqual(sorted(ClassMaster.objects.values_list('class_name', flat=True)),
                         ['BREAKER CIRCUIT', 'VALVE BALL'])
        c = ClassMaster.objects.get(class_name='BREAKER CIRCUIT')
        self.assertEqual((c.noun_id, c.modifier1_id, c.modifier2_id, c.modifier3_id),
                         (self.breaker.id, self.circuit.id, None, None))

    def test_new_template_and_rename_are_picked_up(self):
        sync_classes()
        ClassificationMaster.objects.create(template_id=1003, noun=self.breaker)
        self.circuit.modifier_name = 'MINIATURE'
        self.circuit.save()
        result = sync_classes()
        self.assertEqual(result['created'], 1)
        self.assertEqual(result['updated'], 1)
        self.assertTrue(ClassMaster.objects.filter(class_name='BREAKER', modifier1__isnull=True).exists())
        self.assertTrue(ClassMaster.objects.filter(class_name='BREAKER MINIATURE').exists())

    def test_unused_combination_is_deactivated_not_deleted(self):
        sync_classes()
        ClassificationMaster.objects.filter(template_id=1002).delete()
        self.assertEqual(sync_classes()['deactivated'], 1)
        self.assertFalse(ClassMaster.objects.get(class_name='VALVE BALL').is_active)

    def test_api_lists_active_classes_with_ids(self):
        request = APIRequestFactory().get('/api/class-dropdown/')
        force_authenticate(request, user=SimpleNamespace(id=1, is_authenticated=True, is_superuser=True,
                                                         role=None, role_id=None))
        data = ClassDropdownAPIView.as_view()(request).data
        self.assertEqual([r['class_name'] for r in data], ['BREAKER CIRCUIT', 'VALVE BALL'])
        self.assertEqual(data[0]['noun_id'], self.breaker.id)
        self.assertEqual(data[0]['modifier1_id'], self.circuit.id)
        self.assertIsNone(data[0]['modifier2_id'])
