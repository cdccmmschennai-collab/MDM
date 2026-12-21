"""Employee -> Team Leader approval of material changes (workflow app). Needs PostgreSQL."""
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.models import Page, Role, RolePermission, User
from library.models import (
    AttributeMaster, ClassificationMaster, DisciplineMaster, ItemMaster, ItemMasterAttribute, ItemSource,
    ManufacturerDetails, ManufacturerReferenceDetails, MaterialGroup, NounMaster, UomMaster, ValueMaster,
)
from workflow.models import MaterialChangeRequest as MCR, Team, TeamMembership, WorkflowEvent

API = '/api/workflow/'


class WorkflowTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin', password='x')
        # employees need Create / Edit on Material Enrichment Update, as for a direct save
        self.role = Role.objects.create(name='Workflow Test Engineer')
        page, _ = Page.objects.get_or_create(route='item-master-2', defaults={'name': 'MEU'})
        RolePermission.objects.update_or_create(role=self.role, page=page,
                                                defaults=dict(can_view=True, can_create=True, can_edit=True))
        mk = lambda name, **kw: User.objects.create_user(name, password='x', role=self.role, first_name=name.title(), **kw)
        self.mech_tl, self.elec_tl, self.inst_tl = mk('mechtl'), mk('electl'), mk('insttl')
        self.emp1, self.emp2, self.emp3, self.emp4 = mk('emp1'), mk('emp2'), mk('emp3'), mk('emp4')
        self.mech, self.elec, self.inst = (Team.objects.get_or_create(code=c, defaults={'name': c})[0]
                                           for c in ('MECH', 'ELEC', 'INST'))
        self.api(self.admin).post(f'{API}teams/{self.mech.id}/leader/', {'user_id': self.mech_tl.id}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.elec.id}/leader/', {'user_id': self.elec_tl.id}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.inst.id}/leader/', {'user_id': self.inst_tl.id}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.mech.id}/members/',
                                  {'user_ids': [self.emp1.id, self.emp2.id]}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.elec.id}/members/', {'user_ids': [self.emp3.id]}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.inst.id}/members/', {'user_ids': [self.emp4.id]}, format='json')

        # one enriched material (A1) and one not enriched yet (B1)
        self.uom = UomMaster.objects.create(uom_code='EA')
        self.disc = DisciplineMaster.objects.create(discipline='MECH')
        self.group = MaterialGroup.objects.create(material_group_id='G1')
        self.noun = NounMaster.objects.create(noun_name='GASKET')
        self.template = ClassificationMaster.objects.create(template_id=1001, noun=self.noun)
        self.attr = AttributeMaster.objects.create(attribute_value='TYPE')
        self.v_old, self.v_new = (ValueMaster.objects.create(item_value_description=v, item_value_abbreviation=v)
                                  for v in ('OLD', 'NEW'))
        for code in ('1001', '1002'):
            ItemSource.objects.create(material_code=code, short_desc=f'SRC {code}', uom=self.uom,
                                      discipline=self.disc, material_group=self.group, company_code='C1')
        self.master = ItemMaster.objects.create(
            template=self.template, noun=self.noun, item_code_id='1001', short_desc='GASKET OLD', uom=self.uom,
            discipline=self.disc, material_group=self.group, company_code='C1', po_text='old po')
        ItemMasterAttribute.objects.create(template=self.master, attribute=self.attr, value=self.v_old,
                                           sequence_number=1)

    @staticmethod
    def api(user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def payload(self, code='1001', short_desc='GASKET NEW', po_text='new po', complete=False, **extra):
        master = ItemMaster.objects.filter(item_code_id=code).first()
        return {
            'enriched_data': {
                'id': master.id if master else 0, 'item_code': code, 'template_id': 1001, 'noun': self.noun.id,
                'short_desc': short_desc, 'uom': self.uom.id, 'discipline': self.disc.id,
                'material_group': self.group.id, 'company_code': 'C1', 'po_text': po_text,
                'basic_text': '', 'inspection_text': '', 'internal_comments': '',
                'attributes': [{'attribute': self.attr.id, 'value_id': self.v_new.id, 'sequence_number': 1}],
            },
            'enriched_mf_data': [],
            'isenrichedCompleted': complete,
            **extra,
        }

    def save(self, user, submit=False, **kw):
        return self.api(user).post(f'{API}requests/save/', {**self.payload(**kw), 'submit': submit}, format='json')

    def submit(self, user, **kw):
        r = self.save(user, submit=True, **kw)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()['id']

    def dashboard(self, user, status='SUBMITTED'):
        r = self.api(user).get(f'{API}tl/requests/', {'status': status})
        return r


class EmployeeTests(WorkflowTestCase):
    def test_save_keeps_a_private_draft_and_does_not_touch_the_material(self):
        r = self.save(self.emp1)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'DRAFT')
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET OLD')
        # visible to its author only (not to the TL, not to a teammate)
        self.assertEqual(self.api(self.emp1).get(f'{API}my-requests/').json()['count'], 1)
        self.assertEqual(self.api(self.emp2).get(f'{API}my-requests/').json()['count'], 0)
        self.assertEqual(self.dashboard(self.mech_tl, 'ALL').json()['count'], 0)
        rid = r.json()['id']
        self.assertEqual(self.api(self.mech_tl).get(f'{API}requests/{rid}/').status_code, 404)
        self.assertEqual(self.api(self.emp2).get(f'{API}requests/{rid}/').status_code, 404)

    def test_saving_again_updates_the_same_draft(self):
        first = self.save(self.emp1).json()['id']
        second = self.save(self.emp1, short_desc='GASKET V2').json()['id']
        self.assertEqual(first, second)
        self.assertEqual(MCR.objects.get().payload['enriched_data']['short_desc'], 'GASKET V2')

    def test_one_open_request_per_material(self):
        self.save(self.emp1)
        r = self.save(self.emp3)
        self.assertEqual(r.status_code, 409)
        self.assertIn('Emp1', r.json()['error'])
        mine = self.api(self.emp3).get(f'{API}requests/open/', {'item_code': '1001', 'template_id': 1001}).json()
        self.assertIsNone(mine['request'])
        self.assertEqual(mine['other']['author'], 'Emp1')

    def test_submit_routes_to_the_employees_own_tl_only(self):
        ids = {}
        for user, code in ((self.emp1, '1001'), (self.emp3, '1002')):
            ids[user.username] = self.submit(user, code=code)
        self.assertEqual([r['material_code'] for r in self.dashboard(self.mech_tl).json()['results']], ['1001'])
        self.assertEqual([r['material_code'] for r in self.dashboard(self.elec_tl).json()['results']], ['1002'])
        self.assertEqual(self.dashboard(self.inst_tl).json()['count'], 0)
        self.assertEqual(self.dashboard(self.admin).json()['count'], 2)
        # another team's request is not found, not "forbidden"
        self.assertEqual(self.api(self.elec_tl).get(f"{API}requests/{ids['emp1']}/").status_code, 404)
        r = self.api(self.elec_tl).post(f"{API}requests/{ids['emp1']}/approve/", format='json')
        self.assertEqual(r.status_code, 404)

    def test_dashboard_row_fields(self):
        self.submit(self.emp1)
        found = self.api(self.mech_tl).get(f'{API}tl/requests/', {'search': '100'}).json()
        self.assertEqual(found['count'], 1)
        self.assertEqual(self.api(self.mech_tl).get(f'{API}tl/requests/', {'search': 'zzz'}).json()['count'], 0)
        row = self.dashboard(self.mech_tl).json()['results'][0]
        self.assertEqual((row['employee_name'], row['material_code'], row['material_name'], row['status']),
                         ('Emp1', '1001', 'GASKET NEW', 'SUBMITTED'))
        self.assertIsNotNone(row['submitted_at'])

    def test_submitted_request_cannot_be_edited(self):
        self.submit(self.emp1)
        self.assertEqual(self.save(self.emp1).status_code, 409)

    def test_employee_without_team_cannot_submit(self):
        loner = User.objects.create_user('loner', password='x', role=self.role)
        r = self.save(loner, submit=True)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(MCR.objects.exists())        # the whole save + submit is rolled back

    def test_saving_needs_edit_rights(self):
        viewer = User.objects.create_user('viewer', password='x')
        self.assertEqual(self.save(viewer).status_code, 403)

    def test_withdraw(self):
        rid = self.save(self.emp1).json()['id']
        self.assertEqual(self.api(self.emp2).post(f'{API}requests/{rid}/withdraw/').status_code, 404)
        self.assertEqual(self.api(self.emp1).post(f'{API}requests/{rid}/withdraw/').status_code, 200)
        self.assertEqual(self.save(self.emp3).status_code, 200)    # the material is free again


class ApprovalTests(WorkflowTestCase):
    def test_approve_updates_the_material_record(self):
        rid = self.submit(self.emp1, complete=True)
        detail = self.api(self.mech_tl).get(f'{API}requests/{rid}/').json()
        self.assertTrue(detail['can_review'])
        self.assertFalse(detail['stale'])
        changed = {h['field'] for h in detail['diff']['header'] if h['changed']}
        self.assertEqual(changed, {'short_desc', 'po_text'})
        self.assertEqual(detail['diff']['attributes'][0]['change'], 'changed')

        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', {'remarks': 'ok'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.master.refresh_from_db()
        self.assertEqual((self.master.short_desc, self.master.po_text), ('GASKET NEW', 'new po'))
        self.assertTrue(self.master.isCompleted)
        self.assertEqual(self.master.modified_by, self.emp1.id)       # the employee's edit
        self.assertEqual(self.master.attributes.get().value_id, self.v_new.id)
        req = MCR.objects.get()
        self.assertEqual((req.status, req.reviewer_id), ('APPROVED', self.mech_tl.id))
        # approving twice
        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', format='json')
        self.assertEqual(r.status_code, 409)

    def test_approve_creates_a_record_for_a_material_not_enriched_yet(self):
        rid = self.submit(self.emp1, code='1002')
        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(ItemMaster.objects.get(item_code_id='1002').short_desc, 'GASKET NEW')

    def test_reject_needs_remarks_and_returns_the_request_to_the_employee(self):
        rid = self.submit(self.emp1)
        self.assertEqual(self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': ' '},
                                                     format='json').status_code, 400)
        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'wrong value'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET OLD')        # not touched
        mine = self.api(self.emp1).get(f'{API}requests/open/', {'item_code': '1001', 'template_id': 1001}).json()
        self.assertEqual((mine['request']['status'], mine['request']['remarks']), ('REJECTED', 'wrong value'))
        # correct and resubmit
        self.save(self.emp1, short_desc='GASKET FIXED', submit=True)
        req = MCR.objects.get()
        self.assertEqual((req.status, req.revision), ('SUBMITTED', 2))
        self.assertEqual(req.events.filter(action='RESUBMITTED').count(), 1)

    def test_stale_record_needs_force(self):
        rid = self.submit(self.emp1)
        ItemMaster.objects.filter(pk=self.master.pk).update(po_text='changed meanwhile')
        self.master.refresh_from_db()
        self.master.save()      # bumps modified_date, as any save does
        self.assertTrue(self.api(self.mech_tl).get(f'{API}requests/{rid}/').json()['stale'])
        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', format='json')
        self.assertEqual((r.status_code, r.json()['code']), (409, 'stale'))
        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', {'force': True}, format='json')
        self.assertEqual(r.status_code, 200)

    def test_employee_cannot_approve(self):
        rid = self.submit(self.emp1)
        self.assertEqual(self.api(self.emp2).post(f'{API}requests/{rid}/approve/').status_code, 404)
        self.assertEqual(self.api(self.emp1).get(f'{API}tl/requests/').status_code, 403)

    def test_admin_can_decide_for_any_team(self):
        rid = self.submit(self.emp4)
        self.assertEqual(self.api(self.admin).post(f'{API}requests/{rid}/approve/').status_code, 200)

    def test_history_records_every_step(self):
        rid = self.submit(self.emp1)
        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'no'}, format='json')
        actions = list(WorkflowEvent.objects.filter(request_id=rid).order_by('id').values_list('action', 'actor_username'))
        self.assertEqual(actions, [('SAVED', 'emp1'), ('SUBMITTED', 'emp1'), ('REJECTED', 'mechtl')])
        events = self.api(self.mech_tl).get(f'{API}history/').json()['results']
        self.assertTrue(all(e['team_code'] == 'MECH' for e in events))
        self.assertEqual(self.api(self.elec_tl).get(f'{API}history/', {'item_code': '1001'}).json()['count'], 0)
        self.assertEqual(self.api(self.admin).get(f'{API}history/export/').status_code, 200)


class TeamLeaderDashboardTests(WorkflowTestCase):
    def menu_routes(self, user):
        return [m['url'] for m in self.api(user).get('/api/user-menu/').json()]

    def test_new_tl_gets_a_dashboard_at_once(self):
        new_tl = User.objects.create_user('newtl', password='x')     # no role at all
        self.assertEqual(self.api(new_tl).get(f'{API}tl/summary/').status_code, 403)
        self.assertNotIn('tl-dashboard', self.menu_routes(new_tl))
        rid = self.submit(self.emp1)
        r = self.api(self.admin).post(f'{API}teams/{self.mech.id}/leader/', {'user_id': new_tl.id}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn('tl-dashboard', self.menu_routes(new_tl))
        summary = self.api(new_tl).get(f'{API}tl/summary/').json()
        self.assertEqual((summary['pending'], summary['teams'][0]['code']), (1, 'MECH'))
        # the pending request moved with the team; the old TL no longer has a dashboard
        self.assertEqual(self.dashboard(new_tl).json()['results'][0]['id'], rid)
        self.assertEqual(self.dashboard(self.mech_tl).status_code, 403)
        self.assertNotIn('tl-dashboard', self.menu_routes(self.mech_tl))

    def test_members_see_my_requests_in_the_menu(self):
        self.assertIn('my-requests', self.menu_routes(self.emp1))
        self.assertNotIn('tl-dashboard', self.menu_routes(self.emp1))
        self.assertIn('item-master-2', self.menu_routes(self.emp1))       # role screens unchanged

    def test_team_rules(self):
        # a team member cannot be a TL, a TL cannot be a member
        r = self.api(self.admin).post(f'{API}teams/{self.elec.id}/leader/', {'user_id': self.emp1.id}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.api(self.admin).post(f'{API}teams/{self.elec.id}/members/', {'user_ids': [self.mech_tl.id]},
                                      format='json')
        self.assertEqual(r.status_code, 400)
        # moving an employee to another team
        self.api(self.admin).post(f'{API}teams/{self.elec.id}/members/', {'user_ids': [self.emp2.id]}, format='json')
        self.assertEqual(TeamMembership.objects.get(user=self.emp2).team, self.elec)
        self.assertEqual(self.api(self.emp1).get(f'{API}teams/').status_code, 403)

    def test_request_stays_with_the_team_it_was_submitted_to(self):
        rid = self.submit(self.emp1)
        self.api(self.admin).post(f'{API}teams/{self.elec.id}/members/', {'user_ids': [self.emp1.id]}, format='json')
        self.assertEqual(self.dashboard(self.mech_tl).json()['results'][0]['id'], rid)


class DirectSaveTests(WorkflowTestCase):
    """PUT im-dropdown/ (Material Enrichment save)."""

    def put(self, user):
        return self.api(user).put('/api/im-dropdown/', self.payload(), format='json')

    def test_flag_off_nothing_changes(self):
        self.assertEqual(self.put(self.emp1).status_code, 200)
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET NEW')
        me = self.api(self.emp1).get(f'{API}me/').json()
        self.assertEqual((me['mode'], me['team']['code'], me['team']['leader']['name']), ('direct', 'MECH', 'Mechtl'))

    @override_settings(WORKFLOW_ENFORCED=True)
    def test_flag_on_only_tl_and_admin_save_directly(self):
        self.assertEqual(self.put(self.emp1).status_code, 403)
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET OLD')
        self.assertEqual(self.api(self.emp1).get(f'{API}me/').json()['mode'], 'request')
        self.assertEqual(self.put(self.mech_tl).status_code, 200)
        self.assertEqual(self.put(self.admin).status_code, 200)


class MyWorkTests(WorkflowTestCase):
    """My Work dashboard of the "user" role and the screens behind its cards."""

    def setUp(self):
        super().setUp()
        for route in ('my-work', 'new-material-request', 'all-materials', 'audit-trail'):
            RolePermission.objects.update_or_create(role=self.role, page=Page.objects.get(route=route),
                                                    defaults={'can_view': True})

    def materials(self, user, **params):
        r = self.api(user).get(f'{API}materials/', params)
        self.assertEqual(r.status_code, 200, r.content)
        return {m['material_code']: m for m in r.json()['results']}

    def test_needs_the_page_right(self):
        other = User.objects.create_user('norole', password='x')
        for url in ('my-work/summary/', 'materials/'):
            self.assertEqual(self.api(other).get(API + url).status_code, 403, url)
            self.assertEqual(self.api(self.emp1).get(API + url).status_code, 200, url)

    def summary(self, user):
        d = self.api(user).get(f'{API}my-work/summary/').json()
        return {k: v for k, v in d.items() if v and k != 'materials'}

    def mine(self, user, status):
        return self.api(user).get(f'{API}my-requests/', {'status': status}).json()['results']

    def test_lists_and_counts_follow_the_request(self):
        """Save -> Submit -> Returned -> corrected draft -> Resubmit -> Approved."""
        self.assertEqual(self.summary(self.emp1), {})
        self.save(self.emp1)
        self.assertEqual(self.summary(self.emp1), {'drafts': 1, 'total': 1})
        self.assertEqual((len(self.mine(self.emp1, 'DRAFT')), self.mine(self.emp1, 'SENT')), (1, []))

        rid = self.submit(self.emp1)
        self.assertEqual(self.summary(self.emp1), {'submitted': 1, 'total': 1})
        self.assertEqual(self.mine(self.emp1, 'DRAFT'), [])
        self.assertEqual([r['status'] for r in self.mine(self.emp1, 'SENT')], ['SUBMITTED'])

        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'Wrong rating'}, format='json')
        self.assertEqual(self.summary(self.emp1), {'returned': 1, 'total': 1})
        row, = self.mine(self.emp1, 'REJECTED')
        self.assertEqual((row['reviewer_name'], row['reviewer_role'], row['remarks']),
                         ('Mechtl', 'Team Leader (MECH)', 'Wrong rating'))
        self.assertEqual(self.mine(self.emp1, 'DRAFT'), [])
        self.assertEqual([r['status'] for r in self.mine(self.emp1, 'SENT')], ['REJECTED'])

        self.save(self.emp1)          # corrected, not sent yet
        self.assertEqual(self.summary(self.emp1), {'drafts': 1, 'total': 1})
        self.assertEqual((self.mine(self.emp1, 'REJECTED'), self.mine(self.emp1, 'SENT')), ([], []))
        self.submit(self.emp1)
        self.assertEqual(self.summary(self.emp1), {'submitted': 1, 'total': 1})
        self.api(self.admin).post(f'{API}requests/{rid}/approve/', {}, format='json')
        self.assertEqual(self.summary(self.emp1), {'completed': 1, 'total': 1})
        row, = self.mine(self.emp1, 'SENT')
        self.assertEqual((row['status'], row['reviewer_role']), ('APPROVED', 'Admin'))
        # every change is kept, with who did it
        events = self.api(self.emp1).get(f'{API}requests/{rid}/').json()['events']
        self.assertEqual([e['to_status'] for e in events if e['from_status'] != e['to_status']],
                         ['DRAFT', 'SUBMITTED', 'REJECTED', 'DRAFT', 'SUBMITTED', 'APPROVED'])
        self.assertTrue(all(e['actor_name'] and e['at'] for e in events))

    def test_other_users_work_is_never_included(self):
        self.submit(self.emp1, code='1001')
        self.save(self.emp1, code='1002')
        for user in (self.emp2, self.mech_tl):
            self.assertEqual(self.summary(user), {})
            self.assertEqual((self.mine(user, 'DRAFT'), self.mine(user, 'SENT')), ([], []))

    def test_submitted_items_latest_first_and_withdrawn_not_counted(self):
        self.submit(self.emp1, code='1002')
        self.submit(self.emp1, code='1001')
        self.assertEqual([r['material_code'] for r in self.mine(self.emp1, 'SENT')], ['1001', '1002'])
        other = MCR.objects.get(item_code_id='1002')
        self.api(self.mech_tl).post(f'{API}requests/{other.id}/reject/', {'remarks': 'x'}, format='json')
        self.api(self.emp1).post(f'{API}requests/{other.id}/withdraw/', {}, format='json')
        self.assertEqual(self.summary(self.emp1), {'submitted': 1, 'total': 1})

    def test_material_status(self):
        self.assertEqual({c: m['status'] for c, m in self.materials(self.emp1).items()},
                         {'1001': 'IN_PROGRESS', '1002': 'NOT_STARTED'})
        self.save(self.emp1, code='1002')
        self.assertEqual(self.materials(self.emp1)['1002']['status'], 'DRAFT')
        self.assertEqual(self.materials(self.emp2)['1002']['status'], 'NOT_STARTED')     # a draft is private
        self.submit(self.emp1, code='1002')
        self.assertEqual(self.materials(self.emp2)['1002']['status_label'], 'Waiting for approval')
        self.assertEqual(set(self.materials(self.emp2, status='SUBMITTED')), {'1002'})
        ItemMaster.objects.filter(pk=self.master.pk).update(isCompleted=True)
        self.assertEqual(set(self.materials(self.emp2, status='COMPLETED')), {'1001'})

    def test_duplicate_search(self):
        ItemSource.objects.filter(material_code='1002').update(classification_template=self.template)
        self.assertEqual(set(self.materials(self.emp1, search='1002')), {'1002'})
        self.assertEqual(set(self.materials(self.emp1, search='1002 src')), {'1002'})     # words in any order
        self.assertEqual(set(self.materials(self.emp1, search='old gasket')), {'1001'})   # enriched description
        self.assertEqual(self.materials(self.emp1, search='nothing like it'), {})
        self.assertEqual(self.materials(self.emp1, part_number='X-1'), {})
        row = self.materials(self.emp1)['1002']
        self.assertEqual((row['class_name'], row['selection']['noun']), ('GASKET', self.noun.id))
        mfr = ManufacturerDetails.objects.first() or ManufacturerDetails.objects.create()
        ManufacturerReferenceDetails.objects.create(material_number_id='1002', manufacturer=mfr,
                                                    manufacturer_part_number='AX-100')
        self.assertEqual(set(self.materials(self.emp1, part_number='x-1')), {'1002'})

    def test_search_total_on_every_page(self):
        for page, rows in ((1, 1), (2, 1), (3, 0)):
            r = self.api(self.emp1).get(f'{API}materials/', {'search': '100', 'page': page, 'page_size': 1}).json()
            self.assertEqual((r['count'], len(r['results'])), (2, rows))
