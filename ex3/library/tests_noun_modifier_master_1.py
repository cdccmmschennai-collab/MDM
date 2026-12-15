"""Tests for the Noun Master 1 and Modifier Master 1 Status columns (Used / Not Used in Classification Master)."""
from types import SimpleNamespace

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.models import ClassificationMaster, ModifierMaster, NounMaster
from library.views import ModifierMaster1ViewSet, ModifierMasterViewSet, NounMaster1ViewSet, NounMasterViewSet

ADMIN = SimpleNamespace(id=1, is_authenticated=True, is_superuser=True, role=None, role_id=None)


class NounModifierStatusTests(TestCase):
    def setUp(self):
        self.valve = NounMaster.objects.create(noun_name='VALVE')
        NounMaster.objects.create(noun_name='WIDGET')   # in no template
        self.mods = [ModifierMaster.objects.create(modifier_name=n) for n in ('BALL', 'FLANGED', 'GATE', 'SPARE')]
        ball, flanged, gate, _ = self.mods   # one per position; SPARE is in no template
        ClassificationMaster.objects.create(template_id=1001, noun=self.valve, modifier1=ball, modifier2=flanged,
                                            modifier3=gate)
        ClassificationMaster.objects.create(template_id=1002, noun=self.valve, modifier1=ball)

    def call(self, viewset, request, actions, **kwargs):
        force_authenticate(request, user=ADMIN)
        return viewset.as_view(actions)(request, **kwargs)

    def rows(self, viewset):
        return self.call(viewset, APIRequestFactory().get('/'), {'get': 'list'}).data

    def nouns(self):
        return [(r['noun_name'], r['usage_status']) for r in self.rows(NounMaster1ViewSet)]

    def modifiers(self):
        return [(r['modifier_name'], r['usage_status']) for r in self.rows(ModifierMaster1ViewSet)]

    def test_noun_status_one_row_each(self):
        self.assertEqual(self.nouns(), [('VALVE', 'Used'), ('WIDGET', 'Not Used')])

    def test_modifier_used_in_any_position(self):
        self.assertEqual(self.modifiers(), [('BALL', 'Used'), ('FLANGED', 'Used'), ('GATE', 'Used'),
                                            ('SPARE', 'Not Used')])

    def test_status_follows_classification_master(self):
        ClassificationMaster.objects.filter(template_id=1001).delete()
        self.assertEqual(dict(self.nouns())['VALVE'], 'Used')   # still in the other template
        self.assertEqual([s for _, s in self.modifiers()], ['Used', 'Not Used', 'Not Used', 'Not Used'])
        ClassificationMaster.objects.all().delete()
        self.assertEqual({s for _, s in self.nouns() + self.modifiers()}, {'Not Used'})

    def test_create_and_update_ignore_a_sent_status(self):
        for viewset, field, used in ((NounMaster1ViewSet, 'noun_name', self.valve),
                                     (ModifierMaster1ViewSet, 'modifier_name', self.mods[2])):
            with self.subTest(field=field):
                request = APIRequestFactory().post('/', {field: 'NEW', 'usage_status': 'Used'}, format='json')
                created = self.call(viewset, request, {'post': 'create'})
                self.assertEqual((created.status_code, created.data['usage_status']), (201, 'Not Used'))
                # no annotation on a plain instance: the serializer's own lookup gives the same answer
                self.assertEqual(viewset.serializer_class(used).data['usage_status'], 'Used')
                request = APIRequestFactory().put('/', {field: 'RENAMED', 'usage_status': 'Not Used'}, format='json')
                updated = self.call(viewset, request, {'put': 'update'}, pk=used.pk)
                self.assertEqual((updated.status_code, updated.data['usage_status']), (200, 'Used'))

    def test_original_masters_are_unchanged(self):
        for viewset in (NounMasterViewSet, ModifierMasterViewSet):
            self.assertNotIn('usage_status', self.rows(viewset)[0])
