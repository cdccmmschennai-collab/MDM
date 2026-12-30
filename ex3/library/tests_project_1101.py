"""Project 1101 (MM Auto Generate): session project, page rights, Class page, Material Codes, materials, search."""
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import LoginHistory, Role, User
from core.project_rules import MENU
from library.models import (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue,
    ClassificationValueAttribute, ClassMaster, DisciplineMaster, ItemSource,
    ManufacturerDetails, ManufacturerReferenceDetails, MaterialGroup, ModifierMaster, NounMaster, ProjectConfiguration,
    ProjectHersNumber, ProjectMaterial, ProjectSerial, UomMaster, ValueMaster,
)
from library.services.class_master import sync_classes
from library.services.project_codes import assign_class_codes, assign_discipline_codes
from library.services.project_texts import Row, po_text, reference_details, short_description
from workflow.daily_targets import target_for
from workflow.models import MaterialChangeRequest as MCR, Team, TeamMembership, TLNotification, WorkflowEvent

PASSWORD = 'Str0ng!Passw0rd#'
# many logins per test: the real hasher is slow on purpose
fast_logins = override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])


class Fixture:
    """Two templates (BREAKER CIRCUIT with a mandatory attribute, VALVE BALL) and the masters a material needs."""

    def make_data(self):
        self.breaker = NounMaster.objects.create(noun_name='BREAKER')
        self.valve = NounMaster.objects.create(noun_name='VALVE')
        self.circuit = ModifierMaster.objects.create(modifier_name='CIRCUIT')
        self.ball = ModifierMaster.objects.create(modifier_name='BALL')
        self.template = ClassificationMaster.objects.create(template_id=1001, noun=self.breaker, modifier1=self.circuit)
        ClassificationMaster.objects.create(template_id=1002, noun=self.valve, modifier1=self.ball)
        self.voltage = AttributeMaster.objects.create(attribute_value='VOLTAGE')
        self.colour = AttributeMaster.objects.create(attribute_value='COLOUR')
        ClassificationMasterAttribute.objects.create(template=self.template, attribute=self.voltage,
                                                     sequence_number=1, mandatory=True)
        self.v230 = ValueMaster.objects.create(item_value_description='230 VOLT', item_value_abbreviation='230V')
        sync_classes()
        assign_class_codes()
        self.cls = ClassMaster.objects.get(class_name='BREAKER CIRCUIT')
        self.mech = DisciplineMaster.objects.create(discipline='MECH')
        self.elect = DisciplineMaster.objects.create(discipline='ELECT')
        assign_discipline_codes()
        self.mech.refresh_from_db()
        self.uom = UomMaster.objects.create(uom_code='EA', uom_description='EACH')
        self.group = MaterialGroup.objects.create(material_group_id='G1', material_desc='GROUP 1')
        self.maker = ManufacturerDetails.objects.create(manufacturer_code='1', manufacturer_name='ABB')

        # Submit sends a material to the Team Leader of its discipline
        self.leaders = {}
        for code, discipline in (('MECH', self.mech), ('ELEC', self.elect)):
            self.leaders[code] = User.objects.create_user(username=code.lower() + '_tl', password=PASSWORD)
            Team.objects.update_or_create(code=code, defaults={
                'name': code, 'discipline': discipline, 'leader': self.leaders[code], 'is_active': True})

    def login(self, username, project='1101'):
        client = APIClient()
        tokens = client.post('/api/token/', {'username': username, 'password': PASSWORD}, format='json').json()
        client.credentials(HTTP_AUTHORIZATION='Bearer ' + tokens['access'])
        if project:
            assert client.post('/api/project-code/', {'project_code': project}, format='json').status_code == 200
        return client

    def material(self, **changes):
        """A complete material, submitted. Its reference has a part number: indicator 00."""
        return {'class_master': self.cls.id, 'discipline': self.mech.id, 'submit': True,
                'attributes': [{'attribute': self.voltage.id, 'value': self.v230.id}],
                'references': [{'manufacturer': self.maker.id, 'manufacturer_part_number': 'S203'}], **changes}


@fast_logins
class ProjectBase(Fixture, TestCase):
    def setUp(self):
        self.make_data()
        for key, role in (('admin', 'Admin'), ('pm', 'Project Manager'), ('tl', 'Team Leader'),
                          ('ce', 'Catalogue Engineer'), ('user', 'user')):
            User.objects.create_user(username=key, password=PASSWORD, role=Role.objects.get_or_create(name=role)[0])
        User.objects.create_user(username='norole', password=PASSWORD)
        self.everyone = ('admin', 'pm', 'tl', 'ce', 'user', 'norole')
        self.api = self.login('user')

    def create(self, expected=201, **changes):
        resp = self.api.post('/api/project-materials/', self.material(**changes), format='json')
        self.assertEqual(resp.status_code, expected, resp.content)
        return resp.json()

    def decide(self, username, material, verb='approve', expected=200, project='1101', **data):
        request = MCR.objects.filter(project_material=material['id']).latest('id')
        resp = self.login(username, project).post(f'/api/workflow/requests/{request.id}/{verb}/', data, format='json')
        self.assertEqual(resp.status_code, expected, resp.content)
        return resp.json()

    def approve(self, material):
        self.decide('mech_tl', material)
        self.assertEqual(self.decide('pm', material)['status'], 'APPROVED')

    def draft(self, **changes):
        return self.create(submit=False, **changes)

    def put(self, material, expected=200, **changes):
        resp = self.api.put(f"/api/project-materials/{material['id']}/", self.material(**changes), format='json')
        self.assertEqual(resp.status_code, expected, resp.content)
        return resp.json()


class ConfigurationTests(ProjectBase):
    def test_saved_beside_project_1100(self):
        p = ProjectConfiguration.objects.get(project_code='1101')
        self.assertEqual((p.client_name, p.no_of_user, p.coding_logic), ('Material code Generate', '1', 'Auto'))
        self.assertTrue(ProjectConfiguration.objects.filter(project_code='1100').exists())
        # numbering of the first Template Master record still reads Project 1100
        self.assertEqual(ProjectConfiguration.objects.first().project_code, '1100')

    def test_code_is_kept_on_the_session(self):
        self.assertEqual(LoginHistory.objects.latest('id').project_code, '1101')


class AccessTests(ProjectBase):
    def test_every_user_has_the_same_menu(self):
        for key in self.everyone:
            menu = self.login(key).get('/api/user-menu/').json()
            approvals = {'admin': ['my-requests', 'tl-dashboard', 'pm-dashboard', 'team-management', 'workflow-history',
                                   'user-history'],
                         'pm': ['pm-dashboard', 'workflow-history', 'user-history']}.get(key, [])     # 'tl' leads no team
            self.assertEqual([m['url'] for m in menu], [r for r, _ in MENU] + approvals, key)

    def test_masters_are_view_only_also_for_admins(self):
        for key in ('admin', 'tl', 'norole'):
            c = self.login(key)
            for route in ('uom-master-1', 'attribute-master-1', 'discipline-1', 'value-master-1', 'noun-master-1',
                          'modifier-master-1', 'material-group-1', 'data-source-1', 'manufacturer-details-1',
                          'manufacturer-reference-1'):
                self.assertEqual(c.get(f'/api/{route}/').status_code, 200, (key, route))
                self.assertEqual(c.post(f'/api/{route}/', {}, format='json').status_code, 403, (key, route))
                self.assertEqual(c.put(f'/api/{route}/1/', {}, format='json').status_code, 403, (key, route))
                self.assertEqual(c.delete(f'/api/{route}/1/').status_code, 403, (key, route))
            for model in ('uom', 'noun', 'manufacturer-reference'):
                self.assertEqual(c.post('/api/uploadtemplate/', {'model': model}, format='json').status_code, 403)

    def test_old_routes_and_other_pages_are_closed(self):
        c = self.login('admin')
        for url in ('uoms', 'item-source-1', 'classification-master-1', 'project-configuration', 'users', 'roles',
                    'report', 'im-dropdown/?item_code=1', 'cv-dropdown/?level=item_code&page=im', 'class-dropdown',
                    'attribute-value-counts/?template_id=1&attribute_id=1', 'long-text-search',
                    'workflow/me', 'workflow/my-requests', 'workflow/materials', 'workflow/teams/users',
                    'workflow/requests/open', 'workflow/class-assignment', 'item-master'):
            url = f'/api/{url}' if '?' in url else f'/api/{url}/'
            self.assertEqual(c.get(url).status_code, 403, url)

    def test_adnoc_references_cannot_be_exported(self):
        c = self.login('admin')
        resp = c.post('/api/start-download/', {'model': 'manufacturer-reference', 'type': 'data'}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_project_1100_session_is_unchanged(self):
        for project in ('1100', None):
            c = self.login('admin', project)
            urls = {m['url'] for m in c.get('/api/user-menu/').json()}
            self.assertIn('project-configuration', urls)
            self.assertNotIn('class-master', urls)
            self.assertEqual(c.post('/api/uom-master-1/', {'uom_code': 'KG', 'uom_description': f'K{project}'},
                                    format='json').status_code, 201 if project else 400)   # second time: exists
            self.assertNotIn('discipline_code', c.get('/api/discipline-1/').json()[0])
            for url in ('project-materials', 'project-classes'):
                self.assertEqual(c.get(f'/api/{url}/').status_code, 403)

    def test_own_account_still_opens(self):
        for url in ('me', 'my-account', 'my-login-history'):
            self.assertEqual(self.api.get(f'/api/{url}/').status_code, 200, url)


class ClassPageTests(ProjectBase):
    def add(self, client=None, **data):
        return (client or self.admin).post('/api/project-classes/', data, format='json')

    def setUp(self):
        super().setUp()
        self.admin = self.login('admin')

    def test_codes_start_at_1000_by_name(self):
        rows = self.api.get('/api/project-classes/').json()
        self.assertEqual([(r['class_code'], r['class_name']) for r in rows],
                         [('1000', 'BREAKER CIRCUIT'), ('1001', 'VALVE BALL')])

    def test_only_admin_adds_and_edits(self):
        for key in self.everyone[1:]:
            c = self.login(key)
            self.assertEqual(self.add(c, noun=self.valve.id).status_code, 403, key)
            self.assertEqual(c.put(f'/api/project-classes/{self.cls.id}/', {}, format='json').status_code, 403, key)
        self.assertIn(self.admin.delete(f'/api/project-classes/{self.cls.id}/').status_code, (403, 405))

    def test_new_class_gets_the_next_code_and_stays_out_of_project_1100(self):
        resp = self.add(noun=self.valve.id)
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual((resp.json()['class_code'], resp.json()['class_name']), ('1002', 'VALVE'))
        sync_classes()                                    # what Project 1100 runs with its Class dropdown
        cls = ClassMaster.objects.get(class_code='1002')
        self.assertFalse(cls.is_active)
        names = [r['class_name'] for r in self.login('admin', '1100').get('/api/class-dropdown/').json()]
        self.assertEqual(names, ['BREAKER CIRCUIT', 'VALVE BALL'])
        self.assertEqual(len(self.api.get('/api/project-classes/').json()), 3)

    def test_wrong_or_duplicate_classes_are_refused(self):
        self.assertEqual(self.add().status_code, 400)
        self.assertEqual(self.add(noun=self.breaker.id, modifier1=self.circuit.id).status_code, 400)
        self.assertEqual(self.add(noun=self.valve.id, modifier2=self.ball.id).status_code, 400)
        self.assertEqual(self.add(noun=self.valve.id, modifier1=self.circuit.id, modifier2=self.circuit.id).status_code, 400)
        self.assertEqual(self.add(noun=self.valve.id, class_name='breaker circuit').status_code, 400)
        none = ModifierMaster.objects.create(modifier_name='---')
        self.assertEqual(self.add(noun=self.valve.id, modifier1=none.id).status_code, 400)

    def test_edit_never_changes_the_code_nor_a_template_combination(self):
        url = f'/api/project-classes/{self.cls.id}/'
        row = self.admin.put(url, {'class_name': 'MCB', 'noun': self.valve.id, 'class_code': '5000'}, format='json').json()
        self.assertEqual((row['class_name'], row['class_code'], row['noun']), ('MCB', '1000', self.breaker.id))
        self.cls.refresh_from_db()
        self.assertEqual(self.cls.class_name, 'BREAKER CIRCUIT')           # name in Project 1100
        new = self.add(noun=self.valve.id).json()
        row = self.admin.put(f"/api/project-classes/{new['id']}/", {'noun': self.breaker.id}, format='json').json()
        self.assertEqual((row['class_name'], row['class_code']), ('BREAKER', new['class_code']))

    def test_no_code_after_9999(self):
        ClassMaster.objects.filter(pk=self.cls.pk).update(class_code='9999')
        resp = self.add(noun=self.valve.id)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('9999', resp.json()['detail'][0] if isinstance(resp.json()['detail'], list) else resp.json()['detail'])


class MaterialCodeTests(ProjectBase):
    def test_examples_of_the_requirement(self):
        DisciplineMaster.objects.filter(pk=self.mech.pk).update(discipline_code='12')
        self.assertEqual(self.create()['material_code'], '100012000001')
        self.assertEqual(self.create(references=[])['material_code'], '100012010002')

    def test_disciplines_are_numbered_from_01_and_serial_is_for_the_whole_project(self):
        self.assertEqual(self.create()['material_code'], '100001000001')
        valve = ClassMaster.objects.get(class_name='VALVE BALL')
        self.assertEqual(self.create(class_master=valve.id, discipline=self.elect.id, attributes=[])['material_code'],
                         '100102000002')
        new = DisciplineMaster.objects.create(discipline='CIVIL')          # added later, no code yet
        Team.objects.create(code='CIV', name='CIVIL', discipline=new, leader=self.leaders['MECH'])
        self.assertEqual(self.create(discipline=new.id)['material_code'], '100003000003')

    def test_part_number_of_a_reference_counts(self):
        ref = [{'manufacturer': self.maker.id, 'manufacturer_part_number': 'X1'}]
        for refs, indicator in ((ref, '00'), ([], '01')):
            self.assertEqual(self.create(references=refs)['material_code'][6:8], indicator)

    def test_code_used_in_project_1100_is_skipped(self):
        ItemSource.objects.create(material_code='100001000001', short_desc='X', uom=self.uom, discipline=self.mech,
                                  material_group=self.group, company_code='A')
        self.assertEqual(self.create()['material_code'], '100001000002')

    def test_limit_of_9999(self):
        ProjectSerial.objects.create(project_code='1101', last_serial=9998)
        self.assertEqual(self.create()['material_code'][-4:], '9999')
        self.assertIn('9999', str(self.create(expected=400)))

    def test_refused_material_uses_no_number(self):
        self.create(expected=400, attributes=[])                            # mandatory VOLTAGE missing
        for field in ('class_master', 'discipline'):
            self.create(expected=400, **{field: None})
        self.assertEqual(self.create()['material_code'][-4:], '0001')

    def test_code_never_changes_on_edit(self):
        m = self.create()
        valve = ClassMaster.objects.get(class_name='VALVE BALL')
        for _ in range(2):
            self.approve(m)
            row = self.put(m, class_master=valve.id, references=[], attributes=[], material_code='999999999999')
            self.assertEqual((row['material_code'], row['short_desc']), (m['material_code'], 'VALVE,BALL'))
            self.assertEqual(row['submitted_date'], m['submitted_date'])
        self.assertEqual(ProjectMaterial.objects.get().serial, 1)
        self.assertEqual(ProjectSerial.objects.get().last_serial, 1)


class DraftTests(ProjectBase):
    def test_a_draft_has_no_code_and_uses_no_number(self):
        d = self.draft(discipline=None, attributes=[], references=[])
        self.assertEqual((d['material_code'], d['submitted_date'], d['short_desc'], d['po_text']),
                         (None, None, 'BREAKER,CIRCUIT', ''))
        self.assertFalse(ProjectSerial.objects.exists())
        self.create(expected=400, submit=False, class_master=None)
        self.assertEqual(self.create()['material_code'][-4:], '0001')

    def test_submit_gives_the_code_to_the_draft(self):
        d = self.draft(discipline=None, attributes=[])
        self.put(d, expected=400, attributes=[])                            # mandatory VOLTAGE missing
        self.put(d, expected=400, discipline=None)
        self.assertFalse(ProjectSerial.objects.exists())
        m = self.put(d)
        self.assertEqual((m['id'], m['material_code']), (d['id'], '100001000001'))
        self.assertIsNotNone(m['submitted_date'])
        self.assertEqual(ProjectMaterial.objects.count(), 1)

    def test_a_submitted_material_must_stay_complete(self):
        m = self.create()
        self.decide('mech_tl', m, 'reject', remarks='Wrong voltage')
        self.put(m, expected=400, submit=False, attributes=[])
        self.put(m, expected=400, submit=False, discipline=None)
        self.put(m, submit=False)

    def test_only_a_real_true_submits(self):
        for value in (None, 'true', 1, 'false'):
            self.assertIsNone(self.create(submit=value)['material_code'], value)

    def test_queue_shows_drafts_of_everyone_with_their_status(self):
        self.draft(discipline=None)
        self.create()
        rows = self.login('ce').get('/api/project-materials/').json()['results']
        self.assertEqual([(r['status'], r['material_code'], r['discipline_name']) for r in rows],
                         [('Submitted', '100001000001', 'MECH'), ('Draft', None, None)])

    def test_previous_goes_through_submitted_materials_only(self):
        def previous(before=''):
            return self.api.get(f'/api/project-materials/previous/?before={before}').json()['id']
        self.assertIsNone(previous())
        late = self.draft()                     # created first, submitted last
        a, b = self.create(), self.create()
        self.assertEqual([previous(), previous(late['id']), previous(b['id']), previous(a['id']), previous('x')],
                         [b['id'], b['id'], a['id'], None, b['id']])
        self.put(late)
        self.assertEqual([previous(), previous(late['id'])], [late['id'], b['id']])


class TextTests(ProjectBase):
    def rows(self, *values):
        """A class with one mandatory attribute per value, and the rows of a material."""
        ClassificationMasterAttribute.objects.all().delete()
        rows = []
        for i, value in enumerate(values, 1):
            a = AttributeMaster.objects.get_or_create(attribute_value=f'A{i}')[0]
            ClassificationMasterAttribute.objects.create(template=self.template, attribute=a, sequence_number=i,
                                                         mandatory=True)
            rows.append(Row(a.id, a.attribute_value, value))
        return rows

    def short(self, *values):
        return short_description(self.cls, self.rows(*values))

    def test_class_then_mandatory_values_in_the_order_of_the_class(self):
        rows = self.rows('ONE', 'TWO')
        extra = Row(self.colour.id, 'COLOUR', 'RED')
        self.assertEqual(short_description(self.cls, [extra, *reversed(rows)]), 'BREAKER,CIRCUIT,ONE,TWO')
        self.assertEqual(short_description(None, rows), '')
        self.assertEqual(self.short(), 'BREAKER,CIRCUIT')

    def test_value_that_does_not_fit_is_left_out_and_the_next_one_tried(self):
        exact = 'X' * 24                                                    # 15 + comma + 24 = 40
        self.assertEqual(self.short(exact), 'BREAKER,CIRCUIT,' + exact)
        self.assertEqual(len(self.short(exact)), 40)
        self.assertEqual(self.short(exact + 'X', '16A'), 'BREAKER,CIRCUIT,16A')
        self.assertEqual(self.short('A' * 20, 'B' * 20, 'C'), 'BREAKER,CIRCUIT,' + 'A' * 20 + ',C')

    def test_placeholders_are_left_out(self):
        self.assertEqual(self.short('NA', ' --- ', 'n/a', '', '16A'), 'BREAKER,CIRCUIT,16A')
        none = ModifierMaster.objects.create(modifier_name='---')
        cls = ClassMaster(noun=self.valve, modifier1=none, modifier2=self.ball)
        self.assertEqual(short_description(cls, []), 'VALVE,BALL')

    def test_modifiers_and_values_in_their_shortest_form_like_project_1100(self):
        for text, short in (('CIRCUIT', 'CIRCUIT'), ('CIRCUIT', 'CKT'), ('COPPER', 'COPPER'), ('COPPER', 'CU'),
                            ('PTFE', 'RT'), ('BREAKER', 'BRKR'), ('ODD', 'NA')):
            ValueMaster.objects.create(item_value_description=text, item_value_abbreviation=short)
        self.assertEqual(self.short('MOLDED CASE CIRCUIT BREAKER', '3P', '60A', '120/240VAC', '10KA'),
                         'BREAKER,CKT,MCCB,3P,60A,120/240VAC,10KA')
        self.assertEqual(self.short('COPPER', 'PTFE', 'ODD', 'TYPED'), 'BREAKER,CKT,CU,PTFE,ODD,TYPED')

    def test_type_is_mandatory_in_every_class_of_project_1101_only(self):
        kind = AttributeMaster.objects.create(attribute_value='TYPE')
        row = ClassificationMasterAttribute.objects.create(template=self.template, attribute=kind, sequence_number=0,
                                                           mandatory=False)
        url = f'/api/project-materials/class-attributes/?class_id={self.cls.id}'
        self.assertEqual([(a['attribute_name'], a['mandatory']) for a in self.api.get(url).json()],
                         [('TYPE', True), ('VOLTAGE', True)])
        self.assertIn('TYPE', str(self.create(expected=400)))
        rows = [*self.material()['attributes'], {'attribute': kind.id, 'value_text': 'MCB'}]
        self.assertEqual(self.create(attributes=rows)['short_desc'], 'BREAKER,CIRCUIT,MCB,230V')
        row.refresh_from_db()
        self.assertFalse(row.mandatory)

    def test_abbreviation_in_the_description_full_value_in_the_po_text(self):
        m = self.draft(attributes=[{'attribute': self.voltage.id, 'value': self.v230.id},
                                   {'attribute': self.colour.id, 'value_text': 'red'}],
                       short_desc='MINE', po_text='MINE', references=[])
        self.assertEqual(m['short_desc'], 'BREAKER,CIRCUIT,230V')
        self.assertEqual(m['po_text'], 'Classification Text:\n\nVOLTAGE  : 230 VOLT\nCOLOUR   : red')
        m = self.put(m, attributes=[{'attribute': self.voltage.id, 'value_text': '999 VOLT'}], references=[])
        self.assertEqual(m['short_desc'], 'BREAKER,CIRCUIT,999 VOLT')
        self.assertEqual(m['po_text'], 'Classification Text:\n\nVOLTAGE  : 999 VOLT')

    def test_po_text_is_in_columns(self):
        rows = [('TYPE', 'MOLDED CASE CIRCUIT BREAKER'), ('NO. OF POLES', '3P'), ('TERMINAL', '---'), ('COLOUR', ''),
                ('BREAKING CAPACITY', '10KA')]
        self.assertEqual(po_text([Row(i, *r) for i, r in enumerate(rows)]),
                         'Classification Text:\n\n'
                         'TYPE               : MOLDED CASE CIRCUIT BREAKER\n'
                         'NO. OF POLES       : 3P\n'
                         'BREAKING CAPACITY  : 10KA')
        self.assertEqual(po_text([]), '')

    def test_po_text_keeps_every_attribute_in_full(self):
        lines = po_text([Row(i, 'N' * (i % 40 + 1), 'X' * 100) for i in range(60)]).split('\n')[2:]
        self.assertEqual(len(lines), 60)
        self.assertEqual({line.index(':') for line in lines}, {42})
        self.assertTrue(all(line.endswith(': ' + 'X' * 100) for line in lines))

    def test_po_text_has_the_manufacturers_in_their_own_section(self):
        number = self.api.post('/api/project-materials/hers-number/', {
            'manufacturer': self.maker.id, 'manufacturer_part_number': 'S203'}, format='json').json()['hers_number']
        refs = [{'manufacturer': self.maker.id, 'manufacturer_part_number': 'S203', 'drawing_number': 'D-7',
                 'tag_number': '---', 'material_status': 'A'},
                {'manufacturer_name': 'ACME', 'manufacturer_part_number': 'X1', 'oem_model_number': 'M: 5'}]
        text = ('Classification Text:\n\n'
                'VOLTAGE              : 230 VOLT\n\n\n'
                'MPN Text:\n\n'
                'MANUFACTURER NAME    : ABB\n'
                'MANUFACTURER NUMBER  : 1\n'
                'PART NUMBER          : S203\n'
                f'HERS NUMBER          : {number}\n'
                'DRAWING NUMBER       : D-7\n\n'
                'MANUFACTURER NAME    : ACME\n'
                'PART NUMBER          : X1\n'
                'OEM MODEL            : M: 5')
        body = self.material(references=refs)
        self.assertEqual(self.api.post('/api/project-materials/preview/', body, format='json').json()['po_text'], text)
        m = self.draft(references=refs)
        self.assertEqual(m['po_text'], text)
        body = self.material(submit=False)
        del body['references']                                              # not sent: the saved ones stay
        self.assertEqual(self.api.put(f"/api/project-materials/{m['id']}/", body, format='json').json()['po_text'], text)
        saved = ProjectMaterial.objects.get().references.all()              # as the migration builds it
        self.assertEqual(po_text([Row(1, 'VOLTAGE', '230 VOLT')], [reference_details(r) for r in saved]), text)
        self.assertEqual(self.put(m, submit=False, references=[])['po_text'], 'Classification Text:\n\nVOLTAGE  : 230 VOLT')
        self.assertTrue(po_text([], [reference_details(saved.model(manufacturer_name='ACME'))]).startswith('MPN Text:'))

    def test_preview_is_what_gets_saved(self):
        def preview(**body):
            resp = self.api.post('/api/project-materials/preview/', body, format='json')
            self.assertEqual(resp.status_code, 200, resp.content)
            return resp.json()
        self.assertEqual(preview(), {'short_desc': '', 'po_text': ''})
        rows = [{'attribute': self.voltage.id, 'value': self.v230.id}, {'attribute': self.colour.id, 'value_text': 'RED'}]
        m = self.draft(attributes=rows)
        texts = {k: m[k] for k in ('short_desc', 'po_text')}
        refs = self.material()['references']
        self.assertEqual(preview(class_master=self.cls.id, attributes=rows, references=refs), texts)
        self.colour.delete()                                                # its row stays on the material
        self.assertEqual(preview(id=m['id'], class_master=self.cls.id, attributes=rows[:1]), texts)
        self.assertEqual({k: self.put(m, submit=False, attributes=rows[:1])[k] for k in texts}, texts)
        self.assertEqual(ProjectMaterial.objects.count(), 1)


class AttachmentTests(ProjectBase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        media = override_settings(MEDIA_ROOT=self.media)
        media.enable()
        self.addCleanup(media.disable)
        self.url = f"/api/project-materials/{self.draft()['id']}/attachments/"

    def upload(self, name='a.pdf', content=b'%PDF', client=None):
        return (client or self.api).post(self.url, {'file': SimpleUploadedFile(name, content)}, format='multipart')

    def files(self):
        return [p for p in Path(self.media).rglob('*') if p.is_file()]

    def test_upload_list_download_delete(self):
        row = self.upload('data sheet.PDF')
        self.assertEqual(row.status_code, 201, row.content)
        row = row.json()
        self.assertEqual((row['file_name'], row['file_type'], row['file_size']), ('data sheet.PDF', 'pdf', 4))
        self.assertEqual([r['id'] for r in self.api.get(self.url).json()], [row['id']])
        resp = self.api.get(f"{self.url}{row['id']}/download/")
        self.assertEqual(b''.join(resp.streaming_content), b'%PDF')
        self.assertIn('attachment', resp['Content-Disposition'])
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.api.delete(f"{self.url}{row['id']}/").status_code, 204)
        self.assertEqual((self.api.get(self.url).json(), self.files()), ([], []))

    def test_wrong_files_are_refused(self):
        for name, content in (('a.exe', b'x'), ('a', b'x'), ('a.pdf', b'')):
            self.assertEqual(self.upload(name, content).status_code, 400, name)
        self.assertEqual(self.api.post(self.url, {}, format='multipart').status_code, 400)
        self.assertEqual(self.files(), [])

    def test_a_file_belongs_to_its_material_and_project(self):
        pk = self.upload().json()['id']
        other = f"/api/project-materials/{self.draft()['id']}/attachments/{pk}/"
        self.assertEqual(self.api.get(other + 'download/').status_code, 404)
        self.assertEqual(self.api.delete(other).status_code, 404)
        old = self.login('admin', '1100')
        self.assertEqual(self.upload(client=old).status_code, 403)
        for url in (self.url, f'{self.url}{pk}/download/', '/api/project-materials/previous/'):
            self.assertEqual(old.get(url).status_code, 403, url)
        self.assertEqual(old.post('/api/project-materials/preview/', {}, format='json').status_code, 403)


class MaterialTests(ProjectBase):
    def test_everyone_saves_directly(self):
        for key in self.everyone:
            self.api = self.login(key)
            self.create()
        self.assertEqual(self.api.get('/api/project-materials/').json()['count'], len(self.everyone))

    def test_typed_texts_stay_on_the_material(self):
        m = self.create(attributes=[{'attribute': self.voltage.id, 'value_text': '999 VOLT'}],
                        references=[{'manufacturer_name': 'ACME', 'manufacturer_part_number': 'A-1'}])
        self.assertEqual(m['attributes'][0]['value_text'], '999 VOLT')
        self.assertEqual(m['references'][0]['manufacturer_name'], 'ACME')
        self.assertFalse(ValueMaster.objects.filter(item_value_description='999 VOLT').exists())
        self.assertFalse(ManufacturerDetails.objects.filter(manufacturer_name='ACME').exists())
        self.create(expected=400, references=[{'manufacturer_part_number': 'A-1'}])

    def test_text_typed_as_in_the_master_is_the_master_record(self):
        m = self.create(attributes=[{'attribute': self.voltage.id, 'value_text': '230 volt'}],
                        references=[{'manufacturer_name': 'Abb', 'manufacturer_part_number': 'S1'}])
        self.assertEqual((m['attributes'][0]['value'], m['references'][0]['manufacturer']), (self.v230.id, self.maker.id))

    def test_row_of_a_deleted_attribute_is_kept_on_edit(self):
        m = self.draft(attributes=[{'attribute': self.voltage.id, 'value': self.v230.id},
                                   {'attribute': self.colour.id, 'value_text': 'RED'}])
        self.colour.delete()
        resp = self.api.put(f"/api/project-materials/{m['id']}/", self.material(), format='json')
        self.assertEqual({a['attribute_name'] for a in resp.json()['attributes']}, {'VOLTAGE', 'COLOUR'})

    def test_edit_replaces_rows_and_refuses_an_outdated_copy(self):
        m = self.draft()
        url = f"/api/project-materials/{m['id']}/"
        body = self.material(submit=False, modified_date=m['modified_date'], references=[], attributes=[
            {'attribute': self.voltage.id, 'value': self.v230.id}, {'attribute': self.colour.id, 'value_text': 'RED'}])
        first = self.api.put(url, body, format='json')
        self.assertEqual([a['attribute_name'] for a in first.json()['attributes']], ['VOLTAGE', 'COLOUR'])
        self.assertEqual(first.json()['references'], [])
        self.assertEqual(self.api.put(url, body, format='json').status_code, 409)
        body['modified_date'] = first.json()['modified_date']
        self.assertEqual(self.api.put(url, body, format='json').status_code, 200)

    def test_class_attributes(self):
        rows = self.api.get(f'/api/project-materials/class-attributes/?class_id={self.cls.id}').json()
        self.assertEqual(rows, [{'attribute': self.voltage.id, 'attribute_name': 'VOLTAGE', 'mandatory': True}])

    def test_value_dropdown_has_only_values_of_the_class_and_attribute(self):
        def ask(cls=self.cls, attribute=self.voltage, api=self.api):
            return api.get(f'/api/project-materials/attribute-values/?class_id={cls.id}&attribute_id={attribute.id}')

        def value(text, short=''):
            return ValueMaster.objects.create(item_value_description=text, item_value_abbreviation=short)
        v110, dash, red = value('110 VOLT', '110V'), value('---'), value('RED')
        value('999 VOLT')                                                           # used nowhere
        valve = ClassificationMaster.objects.get(template_id=1002)
        rows = [(self.template, v110), (self.template, dash), (self.template, dash), (self.template, dash),
                (self.template, self.v230), (self.template, self.v230), (valve, value('24 VOLT'))]
        for i, (template, v) in enumerate(rows):
            item = ItemSource.objects.create(material_code=f'12000000000{i}', short_desc='X', uom=self.uom,
                                             company_code='A', discipline=self.mech, material_group=self.group)
            material = ClassificationValue.objects.create(template=template, noun=template.noun,
                                                          modifier1=template.modifier1, item_code=item)
            for attribute, x in ((self.voltage, v), (self.colour, red)):
                ClassificationValueAttribute.objects.create(template=material, attribute=attribute, value=x,
                                                            sequence_number=1)
        # most used first, placeholders last
        self.assertEqual([(v['id'], v['item_value_description'], v['item_value_abbreviation'], v['material_count'])
                          for v in ask().json()],
                         [(self.v230.id, '230 VOLT', '230V', 2), (v110.id, '110 VOLT', '110V', 1), (dash.id, '---', '', 3)])
        self.assertEqual([v['item_value_description'] for v in ask(attribute=self.colour).json()], ['RED'])
        self.assertEqual([v['item_value_description'] for v in ask(ClassMaster.objects.get(class_name='VALVE BALL')).json()],
                         ['24 VOLT'])
        # the same answer as the dropdown of Project 1100
        adnoc = self.login('admin', '1100')
        old = adnoc.get(f'/api/attribute-value-counts/?template_id=1001&attribute_id={self.voltage.id}').json()
        self.assertEqual(ask().json(), old)
        self.assertEqual(ask(api=adnoc).status_code, 403)
        for query in ('', f'class_id={self.cls.id}', f'class_id={self.cls.id}&attribute_id=x', f'attribute_id={self.voltage.id}'):
            self.assertEqual(self.api.get('/api/project-materials/attribute-values/?' + query).status_code, 404)

    def test_class_discipline_is_the_one_most_adnoc_materials_have(self):
        def ask(class_id, api=self.api):
            return api.get(f'/api/project-materials/class-discipline/?class_id={class_id}')

        def item(n, discipline):
            ItemSource.objects.create(material_code=f'12000000000{n}', short_desc='X', uom=self.uom, company_code='A',
                                      discipline=discipline, material_group=self.group,
                                      classification_template=self.template)
        self.assertEqual(ask(self.cls.id).json(), {'discipline': None})            # no materials
        item(1, self.elect)
        self.assertEqual(ask(self.cls.id).json(), {'discipline': self.elect.id})
        item(2, self.mech)
        self.assertEqual(ask(self.cls.id).json(), {'discipline': None})            # a tie
        item(3, self.elect)
        self.assertEqual(ask(self.cls.id).json(), {'discipline': self.elect.id})
        self.assertEqual(ask(ClassMaster.objects.get(class_name='VALVE BALL').id).json(), {'discipline': None})
        self.assertEqual([ask(x).status_code for x in ('', 'x', 999999)], [404, 404, 404])
        self.assertEqual(ask(self.cls.id, self.login('user', '1100')).status_code, 403)

    def test_master_deleted_in_project_1100_keeps_the_text(self):
        m = self.create()
        self.v230.delete()
        self.maker.delete()
        m = self.api.get(f"/api/project-materials/{m['id']}/").json()
        self.assertEqual((m['attributes'][0]['value_text'], m['references'][0]['manufacturer_name']), ('230 VOLT', 'ABB'))


class SearchTests(ProjectBase):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cursor:         # used by the fuzzy search; not created by a migration
            cursor.execute('CREATE EXTENSION IF NOT EXISTS fuzzystrmatch')
        ItemSource.objects.create(material_code='900000000001', short_desc='BREAKER ADNOC', uom=self.uom,
                                  discipline=self.mech, material_group=self.group, company_code='A',
                                  classification_template=self.template)
        self.m = self.create(references=[{'manufacturer': self.maker.id, 'manufacturer_part_number': 'S203-C16'}])

    def search(self, client, url='/api/search/', **body):
        resp = client.post(url, body, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp

    def codes(self, client, **body):
        return [r['item_code'] for r in self.search(client, **body).json()['results']]

    def test_item_search_finds_only_the_session_project(self):
        old = self.login('admin', '1100')
        for mode in ('existing', 'enriched'):
            for f in ({'field': 'short_desc', 'operator': 'contains', 'value': 'breaker'},
                      {'field': 'noun', 'operator': '=', 'value': 'breaker'},
                      {'field': 'short_desc', 'operator': 'fuzzy', 'value': 'BREAKER,CIRCUT,230V'}):
                self.assertEqual(self.codes(self.api, table='item_master', data_mode=mode, filters=[f]),
                                 [self.m['material_code']], f)
        self.assertEqual(self.codes(old, table='item_master', filters=[]), ['900000000001'])

    def test_reference_search_and_page(self):
        f = [{'field': 'manufacturer_part_number', 'operator': 'startswith', 'value': 's203'}]
        rows = self.search(self.api, table='manufacturer_reference', filters=f).json()['results']
        self.assertEqual([(r['material_number'], r['manufacturer_name']) for r in rows], [(self.m['material_code'], 'ABB')])
        self.assertEqual(self.search(self.login('admin', '1100'), table='manufacturer_reference', filters=f).json()['count'], 0)
        for q, n in (('', 1), ('abb', 1), (self.m['material_code'], 1), ('zzz', 0)):
            self.assertEqual(self.api.get(f'/api/manufacturer-reference-1/?page=1&search={q}').json()['count'], n, q)

    def test_attribute_search(self):
        def find(client, value, **kw):
            return self.codes(client, url='/api/item-advanced-search/', noun=self.breaker.id,
                              filters=[{'field': str(self.voltage.id), 'operator': '=', 'value': value, **kw}])
        self.assertEqual(find(self.api, self.v230.id), [self.m['material_code']])
        self.assertEqual(find(self.api, '230v', match='text'), [self.m['material_code']])
        self.assertEqual(find(self.api, '400v', match='text'), [])
        values = self.api.get(f'/api/im-attribute-values/?template_id=1001&attribute_id={self.voltage.id}').json()
        self.assertEqual([v['id'] for v in values], [self.v230.id])
        nouns = self.api.get('/api/cm-dropdown/?level=noun').json()
        self.assertEqual([n['noun__noun_name'] for n in nouns], ['BREAKER', 'VALVE'])

    def test_drafts_are_not_found(self):
        self.draft(references=[{'manufacturer': self.maker.id, 'manufacturer_part_number': 'DRAFT-1'}],
                   attributes=[{'attribute': self.voltage.id, 'value_text': '999 VOLT'}])
        self.assertEqual(self.codes(self.api, table='item_master', filters=[]), [self.m['material_code']])
        self.assertEqual(self.search(self.api, table='manufacturer_reference', filters=[]).json()['count'], 1)
        self.assertEqual(self.api.get('/api/manufacturer-reference-1/?page=1&search=DRAFT-1').json()['count'], 0)
        self.assertEqual(self.codes(self.api, url='/api/item-advanced-search/', noun=self.breaker.id, filters=[]),
                         [self.m['material_code']])
        values = self.api.get(f'/api/im-attribute-values/?template_id=1001&attribute_id={self.voltage.id}').json()
        self.assertEqual([v['id'] for v in values], [self.v230.id])

    def test_fields_not_entered_any_more_are_empty(self):
        row = self.search(self.api, table='item_master', filters=[]).json()['results'][0]
        self.assertEqual((row['uom_code'], row['material_group_code'], row['discipline_discipline']), (None, None, 'MECH'))

    def test_exports_follow_the_role(self):
        body = {'table': 'item_master', 'filters': []}
        for url in ('/api/search/item-export/', '/api/item-advanced-search/export/'):
            self.assertEqual(self.login('admin').post(url, body, format='json').status_code, 200, url)
            self.assertEqual(self.login('norole').post(url, body, format='json').status_code, 403, url)


class HersNumberTests(ProjectBase):
    def ref(self, part='S203', **more):
        return {'manufacturer': self.maker.id, 'manufacturer_part_number': part, **more}

    def tick(self, expected=200, **ref):
        resp = self.api.post('/api/project-materials/hers-number/', ref, format='json')
        self.assertEqual(resp.status_code, expected, resp.content)
        return resp.json()['hers_number'] if expected == 200 else str(resp.json())

    def test_the_tick_generates_and_saves_the_number(self):
        self.assertEqual([self.tick(**self.ref('A1')), self.tick(**self.ref('A2'))], ['210100000001', '210100000002'])
        row = ProjectHersNumber.objects.get(hers_number='210100000001')
        self.assertEqual((row.manufacturer_name, row.manufacturer_number, row.manufacturer_part_number, row.project_code),
                         ('ABB', '1', 'A1', '1101'))

    def test_saving_the_material_never_generates_a_number(self):
        for submit in (False, True):
            m = self.create(submit=submit)
            if submit:
                self.approve(m)
            self.assertEqual(self.put(m, submit=submit)['references'][0]['hers_number'], '')
        self.assertFalse(ProjectHersNumber.objects.exists())
        self.approve(m)
        number = self.tick(**self.ref())                    # then the save keeps it on the material
        self.assertEqual(self.put(m)['references'][0]['hers_number'], number)
        self.assertEqual(self.create(submit=False)['references'][0]['hers_number'], number)

    def test_same_manufacturer_and_part_gets_the_same_number(self):
        first = self.tick(**self.ref())
        self.assertEqual(self.tick(**self.ref(' s203 ')), first)
        self.assertEqual(self.tick(manufacturer_name='Abb', manufacturer_part_number='S203'), first)
        self.assertEqual(self.tick(manufacturer_name='ACME', manufacturer_part_number='S203'), '210100000002')
        self.assertEqual(ProjectHersNumber.objects.count(), 2)

    def test_number_stays_on_edit_and_after_a_rename_in_the_master(self):
        number = self.tick(**self.ref())
        m = self.create()
        self.approve(m)
        ManufacturerDetails.objects.filter(pk=self.maker.pk).update(manufacturer_name='ABB LTD')
        row = self.put(m, references=[self.ref(drawing_number='D1')])['references'][0]
        self.assertEqual((row['hers_number'], row['manufacturer_name']), (number, 'ABB LTD'))
        self.assertEqual(self.tick(**self.ref()), number)
        self.approve(m)
        self.assertEqual(self.put(m, references=[self.ref('NEW')])['references'][0]['hers_number'], '')

    def test_a_sent_number_and_project_1100_are_ignored(self):
        item = ItemSource.objects.create(material_code='120000000001', short_desc='X', uom=self.uom, company_code='A',
                                         discipline=self.mech, material_group=self.group)
        ManufacturerReferenceDetails.objects.create(hers_number='210001001812', manufacturer_part_number='S203',
                                                    manufacturer=self.maker, material_number=item)
        sent = self.ref(hers_number='210001001812')
        self.assertEqual(self.create(references=[sent])['references'][0]['hers_number'], '')
        self.assertEqual(self.tick(**sent), '210100000001')
        self.assertEqual(self.login('admin', '1100').post('/api/project-materials/hers-number/', sent,
                                                          format='json').status_code, 403)

    def test_manufacturer_typed_in_full_is_found_in_the_master(self):
        abb = {'id': self.maker.id, 'manufacturer_name': 'ABB', 'manufacturer_code': '1'}
        for name, found in (('ABB', abb), (' abb ', abb), ('AB', None), ('ACME', None), ('', None)):
            resp = self.api.get('/api/project-materials/manufacturer/', {'name': name})
            self.assertEqual(resp.json(), {'manufacturer': found})
        for name, found in (('abb', abb), ('ACME', None)):          # the tick answers with it too
            resp = self.api.post('/api/project-materials/hers-number/',
                                 {'manufacturer_name': name, 'manufacturer_part_number': 'S1'}, format='json')
            self.assertEqual(resp.json()['manufacturer'], found)
        self.assertEqual(self.login('admin', '1100').get('/api/project-materials/manufacturer/?name=ABB').status_code, 403)

    def test_name_and_part_number_are_required(self):
        for ref, text in (({'manufacturer': self.maker.id}, 'Part Number'), (self.ref('  '), 'Part Number'),
                          ({'manufacturer_part_number': 'S203'}, 'Manufacturer Name'), ({}, 'Manufacturer Name')):
            self.assertIn(text, self.tick(expected=400, **ref))
            for submit in (False, True):
                self.assertIn(text, str(self.create(expected=400, submit=submit, references=[self.ref('OK'), ref])))
        self.assertFalse(ProjectHersNumber.objects.exists())
        self.assertEqual(self.tick(**self.ref()), '210100000001')       # no number was used


@fast_logins
class ParallelSaveTests(Fixture, TransactionTestCase):
    def test_twenty_users_at_once_get_twenty_consecutive_codes(self):
        self.make_data()
        ProjectConfiguration.objects.get_or_create(
            project_code='1101', defaults={'nm_code_length': 12, 'seq_code_prefix': 4})
        User.objects.create_user(username='user', password=PASSWORD)
        clients = [self.login('user') for _ in range(20)]
        body = self.material()

        def save(client):
            try:
                return client.post('/api/project-materials/', body, format='json').json()['material_code']
            finally:
                connection.close()

        with ThreadPoolExecutor(20) as pool:
            codes = list(pool.map(save, clients))
        self.assertEqual(sorted(codes), [f'10000100{n:04d}' for n in range(1, 21)])

        def tick(i):                        # every part twice at the same moment
            try:
                return clients[i].post('/api/project-materials/hers-number/', {
                    'manufacturer': self.maker.id, 'manufacturer_part_number': f'P{i % 10}'}, format='json').json()['hers_number']
            finally:
                connection.close()

        with ThreadPoolExecutor(20) as pool:
            numbers = list(pool.map(tick, range(20)))
        self.assertEqual(numbers[:10], numbers[10:])
        self.assertEqual(sorted(numbers[:10]), [str(210100000001 + n) for n in range(10)])


class MyWorkTests(ProjectBase):
    """My Work, as in Project 1100: own lists and counts, all materials, daily target, the analysis containers."""

    def ids(self, api, name):
        return [r['id'] for r in api.get(f'/api/project-materials/?list={name}').json()['results']]

    def summary(self, api=None):
        return (api or self.api).get('/api/workflow/my-work/summary/').json()

    def test_lists(self):
        other = self.login('ce')
        mine, sent = self.draft()['id'], self.create()['id']
        theirs = other.post('/api/project-materials/', self.material(submit=False), format='json').json()['id']
        self.assertEqual(self.ids(self.api, 'queue'), [theirs, mine])       # to be finished, of every user
        self.assertEqual(self.ids(self.api, 'drafts'), [mine])
        self.assertEqual(self.ids(self.api, 'submitted'), [sent])
        self.assertEqual((self.ids(other, 'drafts'), self.ids(other, 'submitted')), ([theirs], []))
        row = self.api.get('/api/project-materials/?list=submitted').json()['results'][0]
        self.assertTrue(row['material_code'] and row['short_desc'] and row['submitted_at'])
        self.put({'id': mine})                                              # begun first, submitted last
        self.assertEqual(self.ids(self.api, 'submitted'), [mine, sent])
        self.assertEqual(self.api.get('/api/project-materials/?list=submitted&search=S203').json()['count'], 2)

    def test_counts_follow_save_submit_and_delete(self):
        def counts(api=None, **expected):
            zero = {'drafts': 0, 'submitted': 0, 'returned': 0, 'completed': 0, 'deleted': 0}
            expected = {**zero, **expected}
            got = self.summary(api)
            got.pop('materials')
            self.assertEqual(got, {**expected, 'total': sum(expected.values())})
        counts()
        a, b = self.draft(), self.draft()
        counts(drafts=2)
        self.put(a)
        counts(drafts=1, submitted=1)
        self.assertEqual(self.api.delete(f"/api/project-materials/{b['id']}/").status_code, 204)
        counts(submitted=1, deleted=1)
        self.decide('mech_tl', a)
        counts(submitted=1, deleted=1)                                      # waiting for the PM
        self.decide('pm', a, 'reject', remarks='No')
        counts(returned=1, deleted=1)
        self.put(a)
        self.approve(a)
        counts(completed=1, deleted=1)
        counts(self.login('ce'))
        self.assertEqual(self.summary(self.login('ce'))['materials'], 1)

    def test_draft_finished_by_another_user_counts_for_that_user(self):
        m, other = self.draft(), self.login('ce')
        self.assertEqual(other.put(f"/api/project-materials/{m['id']}/", self.material(), format='json').status_code, 200)
        self.assertEqual((self.summary()['drafts'], self.summary()['submitted']), (0, 0))
        self.assertEqual(self.summary(other)['submitted'], 1)
        self.approve(m)
        self.put(m)                                     # a later change is work of its own, as in Project 1100
        self.assertEqual((self.summary()['submitted'], self.summary(other)['completed']), (1, 1))
        self.assertEqual([r['status'] for r in other.get('/api/project-materials/?list=submitted').json()['results']],
                         ['Approved'])

    def test_only_an_own_draft_can_be_deleted(self):
        draft, sent = self.draft(), self.create()
        for key in ('ce', 'admin'):
            self.assertEqual(self.login(key).delete(f"/api/project-materials/{draft['id']}/").status_code, 403, key)
        self.assertEqual(self.api.delete(f"/api/project-materials/{sent['id']}/").status_code, 400)
        self.assertEqual(self.login('user', '1100').delete(f"/api/project-materials/{draft['id']}/").status_code, 403)
        self.assertEqual(self.summary()['deleted'], 0)

    def test_a_deleted_draft_is_gone_everywhere_but_kept(self):
        m = self.draft()
        url = f"/api/project-materials/{m['id']}/"
        self.api.delete(url)
        self.assertEqual(self.api.get(url).status_code, 404)
        self.assertEqual(self.api.delete(url).status_code, 404)
        self.put(m, expected=404)                                           # still open on another page
        self.assertEqual(self.api.get('/api/project-materials/').json()['count'], 0)
        self.assertEqual((self.ids(self.api, 'queue'), self.ids(self.api, 'drafts')), ([], []))
        kept = ProjectMaterial.objects.get(pk=m['id'])
        self.assertTrue(kept.deleted_date and kept.attributes.exists())

    def test_daily_production(self):
        a, b, c, d = self.create(), self.create(), self.create(), self.draft()
        day = timezone.now().replace(year=2026, month=3, day=5, hour=23, minute=59)
        ProjectMaterial.objects.filter(pk=a['id']).update(submitted_date=day)
        url, today = '/api/workflow/my-work/daily-production/', timezone.now().date().isoformat()
        data = self.api.get(url).json()
        self.assertEqual((data['today'], data['date'], data['target'], data['completed'], data['worked'], data['percent']),
                         (today, today, 50, 2, 4, 4))
        self.assertEqual(data['days'], [{'day': today, 'count': 2}, {'day': '2026-03-05', 'count': 1}])
        self.assertEqual({r['id']: r['status'] for r in data['results']},
                         {d['id']: 'DRAFT', a['id']: 'SUBMITTED', b['id']: 'SUBMITTED', c['id']: 'SUBMITTED'})
        data = self.api.get(url + '?date=2026-03-05').json()
        self.assertEqual(([r['material_code'] for r in data['results']], data['completed']), ([a['material_code']], 1))
        self.assertEqual(self.api.get(url + '?date=2026-03-06').json()['results'], [])
        for wrong in ('x', '2026-02-31'):
            self.assertEqual(self.api.get(f'{url}?date={wrong}').status_code, 400)
        self.assertEqual(self.login('ce').get(url).json()['days'], [])

    def test_pending_count_is_for_project_1100_only(self):
        url = '/api/workflow/my-work/pending/'
        self.assertEqual(self.login('admin').get(url).status_code, 403)
        self.assertEqual(self.login('admin', '1100').get(url).json(), {'pending': 0})

    def test_weekly_production_shows_the_open_project_per_day(self):
        a, b, c, _ = self.create(), self.create(), self.create(), self.draft()
        today = timezone.now()
        monday = today - timedelta(days=today.weekday())
        for m, at in ((a, monday), (b, monday), (c, monday - timedelta(days=1))):       # c: Sunday of the week before
            ProjectMaterial.objects.filter(pk=m['id']).update(submitted_date=at)
        url = '/api/workflow/my-work/weekly-production/'
        data = self.api.get(url).json()
        self.assertEqual((data['project_code'], data['days'][0]['percent']), ('1101', 4))
        self.assertEqual([d['completed'] for d in data['days']], [2, 0, 0, 0, 0, 0])
        self.assertEqual(data['days'][0]['date'], monday.date().isoformat())
        total = lambda d: sum(day['completed'] for day in d['days'])
        self.assertEqual(total(self.login('ce').get(url).json()), 0)                    # own work only
        other = self.login('admin', '1100').get(url).json()
        self.assertEqual((other['project_code'], total(other)), ('1100', 0))

    def test_all_materials_and_own_requests(self):
        waiting, returned, draft = self.create(), self.create(), self.draft()
        self.decide('mech_tl', returned, 'reject', remarks='Wrong class')
        other = self.login('ce')
        rows = other.get('/api/project-materials/?list=all').json()['results']
        self.assertEqual({r['id']: r['status_code'] for r in rows},
                         {waiting['id']: 'SUBMITTED', returned['id']: 'REJECTED', draft['id']: 'DRAFT'})
        self.assertEqual({r['request'] for r in rows}, {None})              # no review for who has no part in it
        found = other.get('/api/project-materials/?list=all&status=REJECTED').json()['results']
        self.assertEqual([r['id'] for r in found], [returned['id']])
        self.assertEqual(self.ids(other, 'mine'), [])
        self.assertEqual(len(self.ids(self.api, 'mine')), 3)
        self.assertEqual(self.api.get('/api/project-materials/?list=mine&status=OPEN').json()['count'], 3)
        row = self.api.get('/api/project-materials/?list=returned').json()['results'][0]
        self.assertEqual((row['reviewer_name'], row['reviewer_role'], row['remarks'], bool(row['decided_at'])),
                         ('mech_tl', 'Team Leader (MECH)', 'Wrong class', True))
        self.assertEqual(self.api.get(f"/api/workflow/requests/{row['request']}/").status_code, 200)

    def analysis(self, category='', **params):
        return self.api.get('/api/workflow/my-work/analysis/' + (category and category + '/'), params)

    def test_production_analysis(self):
        ClassificationMasterAttribute.objects.create(template=self.template, attribute=self.colour, sequence_number=2)
        full = [{'attribute': self.voltage.id, 'value': self.v230.id}, {'attribute': self.colour.id, 'value_text': 'RED'}]
        done = self.create(attributes=full, basic_text='For panel 7')
        part = self.create()                                                # COLOUR is empty
        pending = self.draft(attributes=[{'attribute': self.colour.id, 'value_text': 'N/A'},
                                         {'attribute': self.voltage.id, 'value_text': '---'}])
        begun = self.draft(attributes=[{'attribute': self.colour.id, 'value_text': 'RED'}], basic_text='Not sent')
        figures = {c: (f['count'], f['base'], f['done']) for c, f in self.analysis().json().items()}
        self.assertEqual(figures, {'missing-attributes': (3, 4, 1), 'mandatory-pending': (1, 3, 2), 'basic-text': (1, 2, 1),
                                   'unchanged-submissions': (0, 0, 0)})
        rows = self.analysis('missing-attributes').json()['results']
        self.assertEqual({r['material_name']: r['filled'] for r in rows if r['status'] == 'SUBMITTED'}, {part['short_desc']: 1})
        self.assertEqual(sorted(len(r['missing']) for r in rows), [1, 1, 2])
        row = self.analysis('mandatory-pending').json()['results'][0]
        self.assertEqual((row['material_name'], row['missing']),
                         (begun['short_desc'], [{'attribute': 'VOLTAGE', 'mandatory': True, 'value': ''}]))
        row = self.analysis('basic-text').json()['results'][0]
        self.assertEqual((row['material_code'], row['basic_text']), (done['material_code'], 'For panel 7'))
        self.assertEqual(self.analysis('missing-attributes', status='DRAFT').json()['total'], 2)
        self.assertEqual(self.analysis('missing-attributes', date='2026-01-01').json()['total'], 0)
        self.assertEqual(self.analysis('x').status_code, 404)
        self.assertTrue(pending)
        other = self.login('ce').get('/api/workflow/my-work/analysis/').json()
        self.assertEqual({f['base'] for f in other.values()}, {0})

    def test_sent_again_without_a_change(self):
        m = self.create()
        for text, count in (('', 1), ('corrected', 0), ('corrected', 1)):
            self.decide('mech_tl', m, 'reject', remarks='Check')
            self.put(m, basic_text=text)
            data = self.analysis('unchanged-submissions').json()
            self.assertEqual((data['count'], data['base'], data['done'], len(data['results'])), (count, 1, count, count))


class ApprovalTests(ProjectBase):
    """User Submit > Team Leader of the discipline > Project Manager, with the requests and screens of Project 1100."""

    def stage(self, material, username='user'):
        return self.login(username).get(f"/api/project-materials/{material['id']}/").json()['approval']

    def queue(self, username, stage='tl', project='1101', **params):
        return self.login(username, project).get(f'/api/workflow/{stage}/requests/', params)

    def codes(self, *args, **params):
        return [r['material_code'] for r in self.queue(*args, **params).json()['results']]

    def test_full_way_to_approved(self):
        m = self.create()
        code = m['material_code']
        self.assertEqual((m['approval']['status'], m['approval']['can_save'], m['approval']['can_submit']),
                         ('SUBMITTED', False, False))
        self.assertEqual((self.codes('mech_tl'), self.codes('elec_tl'), self.codes('pm', 'pm')), ([code], [], []))
        row = self.queue('mech_tl').json()['results'][0]
        self.assertEqual((row['class_name'], row['material_name'], row['employee_name'], row['team_code'],
                          row['project_material']), ('BREAKER CIRCUIT', m['short_desc'], 'user', 'MECH', m['id']))
        self.assertEqual(self.decide('mech_tl', m, remarks='Checked')['status'], 'PENDING_PM')
        self.assertEqual((self.codes('mech_tl'), self.codes('pm', 'pm')), ([], [code]))
        self.assertEqual(self.stage(m)['status_label'], 'Waiting for PM')
        self.assertEqual(self.decide('pm', m, remarks='Good')['status'], 'APPROVED')
        self.assertEqual((self.codes('pm', 'pm'), self.codes('pm', 'pm', status='APPROVED')), ([], [code]))
        self.assertEqual(self.api.get('/api/project-materials/?list=submitted').json()['results'][0]['status'], 'Approved')
        detail = self.login('pm').get(f"/api/workflow/requests/{row['id']}/").json()
        self.assertEqual([(e['action'], e['actor_name'], e['remarks'], bool(e['at'])) for e in detail['events']],
                         [('SUBMITTED', 'user', '', True), ('TL_APPROVED', 'mech_tl', 'Checked', True),
                          ('APPROVED', 'pm', 'Good', True)])
        self.assertEqual(ProjectMaterial.objects.get().material_code, code)

    def test_reviewer_sees_every_detail(self):
        m = self.create(basic_text='For panel 7', attributes=[{'attribute': self.voltage.id, 'value': self.v230.id,
                                                               'data_url': 'https://example.com/a'}])
        request = MCR.objects.get(project_material=m['id'])
        for name in ('mech_tl', 'admin', 'user'):
            data = self.login(name).get(f'/api/workflow/requests/{request.id}/').json()
            header = {h['label']: h['proposed'] for h in data['diff']['header'] if h['changed']}
            self.assertEqual((header['Class'], header['Discipline'], header['Basic Text'], header['PO Text']),
                             ('BREAKER CIRCUIT', 'MECH', 'For panel 7', m['po_text']))
            a, r = data['diff']['attributes'][0], data['diff']['manufacturers'][0]
            self.assertEqual((a['attribute'], a['proposed'], a['proposed_url'], a['change']),
                             ('VOLTAGE', '230 VOLT', 'https://example.com/a', 'added'))
            self.assertEqual((r['manufacturer'], r['part_number'], r['change']), ('ABB', 'S203', 'added'))
            self.assertEqual((data['can_review'], data['is_author']), (name != 'user', name == 'user'))
        for name in ('ce', 'elec_tl', 'pm'):                    # not theirs; the PM only after the TL
            self.assertEqual(self.login(name).get(f'/api/workflow/requests/{request.id}/').status_code, 404, name)

    def test_neither_stage_can_be_skipped(self):
        m = self.create()
        for name in ('pm', 'user', 'ce', 'elec_tl'):
            self.decide(name, m, expected=404)
        self.decide('mech_tl', m)
        for name in ('mech_tl', 'user'):
            self.decide(name, m, expected=404)
        self.assertEqual(self.stage(m)['status'], 'PENDING_PM')
        self.decide('pm', m)
        self.decide('pm', m, expected=409)

    def test_nobody_approves_the_own_material(self):
        self.api = self.login('mech_tl')
        m = self.create()
        self.decide('mech_tl', m, expected=403)

    def test_locked_while_it_waits(self):
        m = self.create()
        for approve in (True, False):
            for name in ('user', 'admin'):
                self.api = self.login(name)
                self.put(m, expected=409, submit=False)
                self.put(m, expected=409)
            if approve:
                self.decide('mech_tl', m)

    def test_rejected_by_the_team_leader(self):
        m = self.create()
        self.decide('mech_tl', m, 'reject', expected=400)                   # remarks are required
        self.decide('mech_tl', m, 'reject', remarks='Wrong voltage')
        stage = self.stage(m)
        self.assertEqual((stage['status'], stage['remarks'], stage['can_save'], stage['can_submit']),
                         ('REJECTED', 'Wrong voltage', True, True))
        returned = self.api.get('/api/project-materials/?list=returned').json()['results']
        self.assertEqual([(r['id'], r['status'], r['remarks']) for r in returned], [(m['id'], 'Rejected', 'Wrong voltage')])
        self.assertEqual(self.api.get('/api/workflow/my-work/summary/').json()['returned'], 1)
        self.assertEqual(self.login('ce').get('/api/project-materials/?list=returned').json()['count'], 0)
        user, self.api = self.api, self.login('ce')
        self.put(m, expected=403)                                           # only who submitted it corrects it
        self.api = user
        self.assertEqual(self.put(m, submit=False, basic_text='corrected')['approval']['status'], 'REJECTED')
        again = self.put(m, basic_text='corrected')
        self.assertEqual((again['material_code'], again['approval']['status']), (m['material_code'], 'SUBMITTED'))
        request = MCR.objects.get()
        self.assertEqual((request.revision, request.payload['enriched_data']['basic_text']), (2, 'corrected'))
        self.assertEqual(self.codes('mech_tl'), [m['material_code']])
        self.assertFalse(TLNotification.objects.exists())

    def test_rejected_by_the_project_manager_starts_again_at_the_team_leader(self):
        m = self.create()
        self.decide('mech_tl', m)
        self.decide('pm', m, 'reject', remarks='Class is wrong')
        bell = self.login('mech_tl').get('/api/workflow/notifications/').json()
        self.assertEqual((bell['unread'], bell['results'][0]['material_code'], bell['results'][0]['rejection_notes']),
                         (1, m['material_code'], 'Class is wrong'))
        self.assertEqual(self.login('mech_tl', '1100').get('/api/workflow/notifications/').json()['results'], [])
        self.put(m)
        self.assertEqual((self.codes('mech_tl'), self.codes('pm', 'pm')), ([m['material_code']], []))
        self.approve(m)

    def test_change_of_an_approved_material_is_approved_again(self):
        m = self.create()
        self.approve(m)
        self.put(m, expected=409, submit=False)
        user, self.api = self.api, self.login('ce')
        changed = self.put(m, basic_text='new text')
        self.assertEqual((changed['material_code'], changed['approval']['status']), (m['material_code'], 'SUBMITTED'))
        request = MCR.objects.latest('id')
        self.assertEqual((MCR.objects.count(), request.author.username), (2, 'ce'))
        diff = self.login('mech_tl').get(f'/api/workflow/requests/{request.id}/').json()['diff']
        self.assertEqual([(h['label'], h['current'], h['proposed']) for h in diff['header'] if h['changed']],
                         [('Basic Text', '', 'new text')])
        self.assertEqual(diff['changed_count'], 1)
        self.approve(m)
        self.assertEqual(ProjectSerial.objects.get().last_serial, 1)

    def test_no_team_leader_no_code(self):
        Team.objects.filter(code='MECH').update(leader=None)
        self.create(expected=400)
        Team.objects.filter(code='MECH').update(is_active=False)
        self.create(expected=400)
        self.assertFalse(ProjectMaterial.objects.exists() or ProjectSerial.objects.exists())
        self.assertEqual(self.create(discipline=self.elect.id)['material_code'][-4:], '0001')
        self.draft()

    def test_projects_never_mix(self):
        m = self.create()
        source = ItemSource.objects.create(
            material_code='1100001', short_desc='ADNOC', uom=self.uom, discipline=self.mech, material_group=self.group,
            company_code='C1')
        adnoc = MCR.objects.create(item_code=source, template_id=1001, author=User.objects.get(username='user'),
                                   team=Team.objects.get(code='MECH'), status='SUBMITTED', submitted_at=timezone.now(),
                                   payload={'enriched_data': {'short_desc': 'ADNOC'}})
        WorkflowEvent.objects.create(request=adnoc, team=adnoc.team, action='SUBMITTED', to_status='SUBMITTED')
        for name in ('mech_tl', 'admin'):
            self.assertEqual(self.codes(name), [m['material_code']])
            self.assertEqual(self.codes(name, project='1100'), ['1100001'])
            for project, code in (('1101', m['material_code']), ('1100', '1100001')):
                c = self.login(name, project)
                self.assertEqual(c.get('/api/workflow/tl/summary/').json()['pending'], 1)
                events = c.get('/api/workflow/history/').json()['results']
                self.assertEqual({e['material_code'] for e in events}, {code})
                self.assertEqual(c.get('/api/workflow/history/', {'item_code': code}).json()['count'], 1)
                self.assertEqual(c.get('/api/workflow/history/export/').status_code, 200)
        self.assertEqual(self.codes('admin', search=m['material_code']), [m['material_code']])
        self.assertEqual(self.codes('admin', search='nothing'), [])
        self.decide('mech_tl', m, expected=404, project='1100')
        url = f'/api/workflow/requests/{adnoc.id}/'
        for resp in (self.login('mech_tl').get(url), self.login('mech_tl').post(url + 'approve/')):
            self.assertEqual(resp.status_code, 404)
        c = self.login('user', '1100')
        self.assertEqual([r['material_code'] for r in c.get('/api/workflow/my-requests/').json()['results']], ['1100001'])
        self.assertNotIn('project_material', c.get('/api/workflow/my-requests/').json()['results'][0])
        teams = self.login('admin', '1100').get('/api/workflow/teams/').json()
        self.assertEqual({t['code']: t['pending_count'] for t in teams if t['pending_count']}, {'MECH': 1})
        self.decide('mech_tl', m)
        self.assertEqual(self.login('pm', '1100').get('/api/workflow/pm/summary/').json()['pending'], 0)
        self.assertEqual(self.login('pm').get('/api/workflow/pm/summary/').json()['pending'], 1)

    def test_submissions_do_not_count_in_project_1100(self):
        self.create()
        user = User.objects.get(username='user')
        from workflow import services, user_history, work_analysis
        today = timezone.now().date()
        self.assertEqual(services.daily_production(user, today), ([], 0))
        self.assertEqual(work_analysis._work(user), [])
        self.assertEqual([(r['completed'], r['activities']) for r in user_history.rows(user, [user], today, today)], [(0, 0)])
        self.assertNotIn('my-requests', {m['url'] for m in self.login('user', '1100').get('/api/user-menu/').json()})

    def test_only_approval_calls_are_open(self):
        m = self.create()
        request = MCR.objects.get(project_material=m['id'])
        for verb in ('submit', 'withdraw'):
            self.assertEqual(self.api.post(f'/api/workflow/requests/{request.id}/{verb}/').status_code, 403)
        self.assertEqual(self.api.get('/api/workflow/tl/requests/').status_code, 403)
        self.assertEqual(self.login('mech_tl').get('/api/workflow/pm/requests/').status_code, 403)

    def test_workflow_menu_follows_the_role(self):
        def shown(name, project='1101'):
            return {m['url'] for m in self.login(name, project).get('/api/user-menu/').json()} & {
                'my-requests', 'tl-dashboard', 'pm-dashboard', 'class-assignment', 'team-management', 'workflow-history',
                'user-history'}
        self.assertEqual(shown('user'), set())
        self.create()
        self.assertEqual((shown('user'), shown('user', '1100')), ({'my-requests'}, set()))
        self.assertEqual(shown('mech_tl'), {'tl-dashboard', 'workflow-history', 'user-history'})
        TeamMembership.objects.create(team=Team.objects.get(code='MECH'), user=User.objects.get(username='ce'))
        self.assertEqual(shown('ce'), {'my-requests'})

    def test_teams_are_view_only(self):
        self.create()
        c = self.login('admin')
        teams = {t['code']: t for t in c.get('/api/workflow/teams/').json()}
        self.assertEqual((teams['MECH']['pending_count'], teams['MECH']['leader']['name']), (1, 'mech_tl'))
        url = f"/api/workflow/teams/{teams['MECH']['id']}/"
        for resp in (c.post('/api/workflow/teams/', {'code': 'X', 'name': 'X'}), c.patch(url, {'name': 'X'}),
                     c.post(url + 'leader/', {}), c.post(url + 'members/', {})):
            self.assertEqual(resp.status_code, 403)
        for name in ('mech_tl', 'pm', 'user'):
            self.assertEqual(self.login(name).get('/api/workflow/teams/').status_code, 403, name)

    def test_user_history_and_targets_of_this_project(self):
        m = self.create()
        self.draft()
        self.decide('mech_tl', m)
        TeamMembership.objects.create(team=Team.objects.get(code='MECH'), user=User.objects.get(username='user'))
        user, today = User.objects.get(username='user'), timezone.now().date().isoformat()

        def row(project, name='mech_tl'):
            c = self.login(name, project)
            rows = [r for r in c.get('/api/workflow/user-history/').json()['results'] if r['user_id'] == user.id]
            return c, rows and {k: rows[0][k] for k in ('target', 'completed', 'pending', 'activities')}
        c, mine = row('1101')
        self.assertEqual(mine, {'target': 50, 'completed': 1, 'pending': 49, 'activities': 1})
        self.assertIn(user.id, [u['id'] for u in c.get('/api/workflow/user-targets/').json()['users']])
        resp = c.post('/api/workflow/user-targets/', {'user_ids': [user.id], 'target': 5, 'date': today}, format='json')
        self.assertEqual(resp.json(), {'updated': 1})
        self.assertEqual(row('1101')[1]['target'], 5)
        self.assertEqual(self.api.get('/api/workflow/my-work/daily-production/').json()['percent'], 20)
        detail = c.get(f'/api/workflow/user-history/{user.id}/').json()
        self.assertEqual([(a['action'], a['material_code']) for a in detail['activities'] if a['material_code']],
                         [('SUBMITTED', m['material_code'])])
        self.assertEqual((row('1100')[1]['completed'], row('1100')[1]['activities']), (0, 0))
        self.assertEqual((target_for(user, timezone.now().date()), target_for(user, timezone.now().date(), auto=True)), (50, 5))
        self.assertEqual(self.api.get('/api/workflow/user-history/').status_code, 403)

    def test_files_stay_while_it_waits(self):
        m = self.create()
        url = f"/api/project-materials/{m['id']}/attachments/"
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            row = self.api.post(url, {'file': SimpleUploadedFile('a.pdf', b'x')}, format='multipart')
            self.assertEqual(row.status_code, 201)
            self.assertEqual(self.api.delete(f"{url}{row.json()['id']}/").status_code, 400)
            self.approve(m)
            self.assertEqual(self.api.delete(f"{url}{row.json()['id']}/").status_code, 204)
