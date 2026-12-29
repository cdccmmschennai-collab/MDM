"""Project 1101 (MM Auto Generate): session project, page rights, Class page, Material Codes, materials, search."""
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import LoginHistory, Role, User
from core.project_rules import MENU
from library.models import (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassMaster, DisciplineMaster, ItemSource,
    ManufacturerDetails, MaterialGroup, ModifierMaster, NounMaster, ProjectConfiguration, ProjectMaterial,
    ProjectSerial, UomMaster, ValueMaster,
)
from library.services.class_master import sync_classes
from library.services.project_codes import assign_class_codes, assign_discipline_codes
from library.services.project_texts import Row, po_text, short_description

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

    def draft(self, **changes):
        return self.create(submit=False, **changes)

    def put(self, material, expected=200, **changes):
        resp = self.api.put(f"/api/project-materials/{material['id']}/", self.material(**changes), format='json')
        self.assertEqual(resp.status_code, expected, resp.content)
        return resp.json()


class ConfigurationTests(ProjectBase):
    def test_saved_beside_project_1100(self):
        p = ProjectConfiguration.objects.get(project_code='1101')
        self.assertEqual((p.client_name, p.no_of_user, p.coding_logic), ('MM Auto Generate', '1', 'Auto'))
        self.assertTrue(ProjectConfiguration.objects.filter(project_code='1100').exists())
        # numbering of the first Template Master record still reads Project 1100
        self.assertEqual(ProjectConfiguration.objects.first().project_code, '1100')

    def test_code_is_kept_on_the_session(self):
        self.assertEqual(LoginHistory.objects.latest('id').project_code, '1101')


class AccessTests(ProjectBase):
    def test_every_user_has_the_same_menu(self):
        for key in self.everyone:
            menu = self.login(key).get('/api/user-menu/').json()
            self.assertEqual([m['url'] for m in menu], [r for r, _ in MENU], key)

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
                    'workflow/me', 'workflow/notifications', 'item-master'):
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
        self.assertEqual(self.create(discipline=new.id)['material_code'], '100003000003')

    def test_part_number_of_a_reference_counts(self):
        for part, indicator in (('X1', '00'), ('  ', '01'), ('', '01')):
            ref = [{'manufacturer': self.maker.id}, {'manufacturer': self.maker.id, 'manufacturer_part_number': part}]
            self.assertEqual(self.create(references=ref)['material_code'][6:8], indicator)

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
        for submit in (False, True):
            row = self.put(m, class_master=valve.id, discipline=self.elect.id, references=[], attributes=[],
                           material_code='999999999999', submit=submit)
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
        m = self.create(attributes=[{'attribute': self.voltage.id, 'value': self.v230.id},
                                    {'attribute': self.colour.id, 'value_text': 'red'}],
                        short_desc='MINE', po_text='MINE')
        self.assertEqual(m['short_desc'], 'BREAKER,CIRCUIT,230V')
        self.assertEqual(m['po_text'], 'VOLTAGE  : 230 VOLT\nCOLOUR   : red')
        m = self.put(m, attributes=[{'attribute': self.voltage.id, 'value_text': '999 VOLT'}])
        self.assertEqual(m['short_desc'], 'BREAKER,CIRCUIT,999 VOLT')
        self.assertEqual(m['po_text'], 'VOLTAGE  : 999 VOLT')

    def test_po_text_is_in_columns(self):
        rows = [('TYPE', 'MOLDED CASE CIRCUIT BREAKER'), ('NO. OF POLES', '3P'), ('TERMINAL', '---'), ('COLOUR', ''),
                ('BREAKING CAPACITY', '10KA')]
        self.assertEqual(po_text([Row(i, *r) for i, r in enumerate(rows)]),
                         'TYPE               : MOLDED CASE CIRCUIT BREAKER\n'
                         'NO. OF POLES       : 3P\n'
                         'BREAKING CAPACITY  : 10KA')
        self.assertEqual(po_text([]), '')

    def test_po_text_keeps_every_attribute_in_full(self):
        lines = po_text([Row(i, 'N' * (i % 40 + 1), 'X' * 100) for i in range(60)]).split('\n')
        self.assertEqual(len(lines), 60)
        self.assertEqual({line.index(':') for line in lines}, {42})
        self.assertTrue(all(line.endswith(': ' + 'X' * 100) for line in lines))

    def test_preview_is_what_gets_saved(self):
        def preview(**body):
            resp = self.api.post('/api/project-materials/preview/', body, format='json')
            self.assertEqual(resp.status_code, 200, resp.content)
            return resp.json()
        self.assertEqual(preview(), {'short_desc': '', 'po_text': ''})
        rows = [{'attribute': self.voltage.id, 'value': self.v230.id}, {'attribute': self.colour.id, 'value_text': 'RED'}]
        m = self.create(attributes=rows)
        texts = {k: m[k] for k in ('short_desc', 'po_text')}
        self.assertEqual(preview(class_master=self.cls.id, attributes=rows), texts)
        self.colour.delete()                                                # its row stays on the material
        self.assertEqual(preview(id=m['id'], class_master=self.cls.id, attributes=rows[:1]), texts)
        self.assertEqual({k: self.put(m, attributes=rows[:1])[k] for k in texts}, texts)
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
                        references=[{'manufacturer_name': 'Abb'}])
        self.assertEqual((m['attributes'][0]['value'], m['references'][0]['manufacturer']), (self.v230.id, self.maker.id))

    def test_row_of_a_deleted_attribute_is_kept_on_edit(self):
        m = self.create(attributes=[{'attribute': self.voltage.id, 'value': self.v230.id},
                                    {'attribute': self.colour.id, 'value_text': 'RED'}])
        self.colour.delete()
        resp = self.api.put(f"/api/project-materials/{m['id']}/", self.material(), format='json')
        self.assertEqual({a['attribute_name'] for a in resp.json()['attributes']}, {'VOLTAGE', 'COLOUR'})

    def test_edit_replaces_rows_and_refuses_an_outdated_copy(self):
        m = self.create(references=[{'manufacturer': self.maker.id}])
        url = f"/api/project-materials/{m['id']}/"
        body = self.material(modified_date=m['modified_date'], references=[], attributes=[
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

    def test_master_deleted_in_project_1100_keeps_the_text(self):
        m = self.create(references=[{'manufacturer': self.maker.id}])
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


class MyWorkTests(ProjectBase):
    """The five containers of My Work: queue, own drafts, own submitted materials, counts, Material Codes per day."""

    def ids(self, api, name):
        return [r['id'] for r in api.get(f'/api/project-materials/?list={name}').json()['results']]

    def summary(self, api=None):
        return (api or self.api).get('/api/project-materials/summary/').json()

    def test_lists(self):
        other = self.login('ce')
        mine, sent = self.draft()['id'], self.create()['id']
        theirs = other.post('/api/project-materials/', self.material(submit=False), format='json').json()['id']
        self.assertEqual(self.ids(self.api, 'queue'), [theirs, mine])       # to be finished, of every user
        self.assertEqual(self.ids(self.api, 'drafts'), [mine])
        self.assertEqual(self.ids(self.api, 'submitted'), [sent])
        self.assertEqual((self.ids(other, 'drafts'), self.ids(other, 'submitted')), ([theirs], []))
        row = self.api.get('/api/project-materials/?list=submitted').json()['results'][0]
        self.assertTrue(row['material_code'] and row['short_desc'] and row['submitted_date'])
        self.put({'id': mine})                                              # begun first, submitted last
        self.assertEqual(self.ids(self.api, 'submitted'), [mine, sent])
        self.assertEqual(self.api.get('/api/project-materials/?list=submitted&search=S203').json()['count'], 2)

    def test_counts_follow_save_submit_and_delete(self):
        zero = {'draft': 0, 'submitted': 0, 'deleted': 0, 'today': 0, 'total': 0}
        self.assertEqual(self.summary(), zero)
        a, b = self.draft(), self.draft()
        self.assertEqual(self.summary(), {**zero, 'draft': 2, 'total': 2})
        self.put(a)
        self.assertEqual(self.summary(), {**zero, 'draft': 1, 'submitted': 1, 'today': 1, 'total': 2})
        self.assertEqual(self.api.delete(f"/api/project-materials/{b['id']}/").status_code, 204)
        self.assertEqual(self.summary(), {**zero, 'submitted': 1, 'deleted': 1, 'today': 1, 'total': 2})
        self.assertEqual(self.summary(self.login('ce')), zero)

    def test_draft_finished_by_another_user_counts_for_that_user(self):
        m, other = self.draft(), self.login('ce')
        self.assertEqual(other.put(f"/api/project-materials/{m['id']}/", self.material(), format='json').status_code, 200)
        self.assertEqual((self.summary()['draft'], self.summary()['submitted']), (0, 0))
        self.assertEqual(self.summary(other)['submitted'], 1)
        self.put(m, submit=False)                                           # a later change does not move it
        self.assertEqual(self.summary(other)['submitted'], 1)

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
        a, b, c = self.create(), self.create(), self.create()
        self.draft()
        day = timezone.now().replace(year=2026, month=3, day=5, hour=23, minute=59)
        ProjectMaterial.objects.filter(pk=a['id']).update(submitted_date=day)
        url, today = '/api/project-materials/daily-production/', timezone.now().date().isoformat()
        data = self.api.get(url).json()
        self.assertEqual((data['today'], data['date']), (today, today))
        self.assertEqual(data['days'], [{'day': today, 'count': 2}, {'day': '2026-03-05', 'count': 1}])
        self.assertEqual([r['id'] for r in data['results']], [c['id'], b['id']])
        data = self.api.get(url + '?date=2026-03-05').json()
        self.assertEqual([r['material_code'] for r in data['results']], [a['material_code']])
        self.assertEqual(self.api.get(url + '?date=2026-03-06').json()['results'], [])
        for wrong in ('x', '2026-02-31'):
            self.assertEqual(self.api.get(f'{url}?date={wrong}').status_code, 400)
        self.assertEqual(self.login('ce').get(url).json()['days'], [])
