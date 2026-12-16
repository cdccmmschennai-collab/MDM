"""Tests for attribute-value-counts/ (Material Enrichment Update: existing values of one attribute + material counts)."""
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Page, Role, RolePermission, User
from library.models import (
    AttributeMaster, ClassificationMaster, ClassificationValue, ClassificationValueAttribute, DisciplineMaster,
    ItemMaster, ItemMasterAttribute, ItemSource, MaterialGroup, NounMaster, UomMaster, ValueMaster,
)

URL = '/api/attribute-value-counts/'


class AttributeValueCountsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin1', password='x')
        self.type = AttributeMaster.objects.create(attribute_value='TYPE')
        self.size = AttributeMaster.objects.create(attribute_value='SIZE')
        self.uom = UomMaster.objects.create(uom_code='EA')
        self.discipline = DisciplineMaster.objects.create(discipline='MECH')
        self.group = MaterialGroup.objects.create(material_group_id='G1')
        self.gasket = self.template(1001, 'GASKET')
        self.valve = self.template(1002, 'VALVE')
        self.body, self.bonnet, self.inch, self.dash = (self.value(v) for v in ('BODY', 'BONNET', '1IN', '---'))

    def template(self, template_id, noun):
        return ClassificationMaster.objects.create(
            template_id=template_id, noun=NounMaster.objects.create(noun_name=noun))

    def value(self, text, abbreviation=None):
        return ValueMaster.objects.create(item_value_description=text, item_value_abbreviation=abbreviation or text)

    def source(self, code):
        return ItemSource.objects.get_or_create(material_code=code, defaults=dict(
            short_desc=code, uom=self.uom, discipline=self.discipline, material_group=self.group, company_code='C1'))[0]

    def add(self, model, record, attrs):
        for n, (attribute, value) in enumerate(attrs.items(), 1):
            model.objects.create(template=record, attribute=attribute, value=value, sequence_number=n)

    def existing(self, code, template, attrs):
        record = ClassificationValue.objects.create(template=template, noun=template.noun, item_code=self.source(code))
        self.add(ClassificationValueAttribute, record, attrs)

    def enriched(self, code, template, attrs):
        record = ItemMaster.objects.create(
            template=template, noun=template.noun, item_code=self.source(code), short_desc=code, uom=self.uom,
            discipline=self.discipline, material_group=self.group, company_code='C1')
        self.add(ItemMasterAttribute, record, attrs)

    def get(self, template_id, attribute_id, user=None):
        client = APIClient()
        client.force_authenticate(user or self.admin)
        return client.get(URL, {'template_id': template_id, 'attribute_id': attribute_id})

    def counts(self, template, attribute):
        r = self.get(template.template_id, attribute.id)
        self.assertEqual(r.status_code, 200)
        return [(v['item_value_description'], v['material_count']) for v in r.data]

    def test_only_values_of_the_attribute_and_class(self):
        self.existing('A', self.gasket, {self.type: self.body, self.size: self.inch})
        self.existing('B', self.gasket, {self.type: self.bonnet})
        self.existing('C', self.gasket, {self.type: self.bonnet})
        self.existing('D', self.valve, {self.type: self.body})
        self.assertEqual(self.counts(self.gasket, self.type), [('BONNET', 2), ('BODY', 1)])
        self.assertEqual(self.counts(self.gasket, self.size), [('1IN', 1)])
        self.assertEqual(self.counts(self.valve, self.type), [('BODY', 1)])
        self.assertEqual(self.counts(self.valve, self.size), [])

    def test_existing_and_enriched_count_a_material_once(self):
        self.existing('A', self.gasket, {self.type: self.body})
        self.enriched('A', self.gasket, {self.type: self.body})      # same value: once
        self.existing('B', self.gasket, {self.type: self.body})
        self.enriched('B', self.gasket, {self.type: self.bonnet})    # changed: both values stay listed
        self.enriched('C', self.gasket, {self.type: self.bonnet})    # enriched only
        self.assertEqual(self.counts(self.gasket, self.type), [('BODY', 2), ('BONNET', 2)])

    def test_blank_values_skipped_and_placeholders_last(self):
        for code in 'AB':
            self.existing(code, self.gasket, {self.type: self.dash, self.size: None})
        self.existing('C', self.gasket, {self.type: self.body})
        self.assertEqual(self.counts(self.gasket, self.type), [('BODY', 1), ('---', 2)])
        self.assertEqual(self.counts(self.gasket, self.size), [])

    def test_duplicate_master_values_are_one_entry_with_the_most_used_id(self):
        twin = self.value('BODY')
        other = self.value('BODY', 'BDY')   # different abbreviation: an entry of its own
        self.existing('A', self.gasket, {self.type: self.body})
        self.existing('B', self.gasket, {self.type: twin})
        self.existing('C', self.gasket, {self.type: twin})
        self.existing('D', self.gasket, {self.type: other})
        data = self.get(1001, self.type.id).data
        self.assertEqual([(v['id'], v['item_value_abbreviation'], v['material_count']) for v in data],
                         [(twin.id, 'BODY', 3), (other.id, 'BDY', 1)])

    def test_bad_requests(self):
        self.assertEqual(self.get('', self.type.id).status_code, 400)
        self.assertEqual(self.get(1001, 'x').status_code, 400)

    def test_permissions(self):
        params = {'template_id': 1001, 'attribute_id': self.type.id}
        self.assertEqual(APIClient().get(URL, params).status_code, 401)
        role = Role.objects.create(name='limited')
        viewer = User.objects.create_user('viewer', password='x', role=role)
        self.assertEqual(self.get(1001, self.type.id, viewer).status_code, 403)
        page, _ = Page.objects.get_or_create(route='item-master-2', defaults={'name': 'x'})
        RolePermission.objects.create(role=role, page=page, can_view=True)
        self.assertEqual(self.get(1001, self.type.id, User.objects.get(pk=viewer.pk)).status_code, 200)
