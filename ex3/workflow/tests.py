"""Employee -> Team Leader approval of material changes (workflow app). Needs PostgreSQL."""
import uuid
from datetime import date, datetime, timedelta
from unittest import mock

from django.db import DatabaseError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.models import LoginHistory, Page, Role, RolePermission, User
from library.models import (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValueAttribute, DataSourceMaster,
    DisciplineMaster, ItemMaster, ItemMasterAttribute, ItemSource,
    ManufacturerDetails, ManufacturerReferenceDetails, MaterialGroup, NounMaster, UomMaster, ValueMaster,
)
from library.models import ClassificationValue, ModifierMaster
from workflow import daily_targets, services
from workflow.models import MaterialChangeRequest as MCR, Team, TeamMaterialClass, TeamMembership, TLNotification, UserDailyTarget, WorkflowEvent
from workflow.weekly_production import weekly_production

API = '/api/workflow/'


class WorkflowTestCase(TestCase):
    # The workflow tests use one material class (GASKET) for members of every team. Restricting users to their
    # team's classes is tested on its own (TeamClassVisibilityTests, restrict_classes = True).
    restrict_classes = False

    def setUp(self):
        if not self.restrict_classes:
            patcher = mock.patch('workflow.services.class_scope', return_value=None)
            patcher.start()
            self.addCleanup(patcher.stop)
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
        # migration 0008 makes MECH assigned-only; the tests start without it (AssignedOnlyMembersTests turns it on)
        Team.objects.update(assigned_only=False)
        self.mech.refresh_from_db()
        self.api(self.admin).post(f'{API}teams/{self.mech.id}/leader/', {'user_id': self.mech_tl.id}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.elec.id}/leader/', {'user_id': self.elec_tl.id}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.inst.id}/leader/', {'user_id': self.inst_tl.id}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.mech.id}/members/',
                                  {'user_ids': [self.emp1.id, self.emp2.id]}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.elec.id}/members/', {'user_ids': [self.emp3.id]}, format='json')
        self.api(self.admin).post(f'{API}teams/{self.inst.id}/members/', {'user_ids': [self.emp4.id]}, format='json')
        # final approval after the TL
        pm_role, _ = Role.objects.get_or_create(name='Project Manager')
        self.pm = User.objects.create_user('pm', password='x', role=pm_role, first_name='Pm')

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

    def payload(self, code='1001', short_desc='GASKET NEW', po_text='new po', complete=False, template_id=1001,
                **extra):
        master = ItemMaster.objects.filter(item_code_id=code).first()
        return {
            'enriched_data': {
                'id': master.id if master else 0, 'item_code': code, 'template_id': template_id, 'noun': self.noun.id,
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
        self.assertEqual(row['class_name'], 'GASKET')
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
        # TL approval sends it on to the Project Manager: the record is not touched yet
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET OLD')
        req = MCR.objects.get()
        self.assertEqual((req.status, req.tl_reviewer_id, req.tl_remarks), ('PENDING_PM', self.mech_tl.id, 'ok'))

        r = self.api(self.pm).post(f'{API}requests/{rid}/approve/', {'remarks': 'final'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.master.refresh_from_db()
        self.assertEqual((self.master.short_desc, self.master.po_text), ('GASKET NEW', 'new po'))
        self.assertTrue(self.master.isCompleted)
        self.assertEqual(self.master.modified_by, self.emp1.id)       # the employee's edit
        self.assertEqual(self.master.attributes.get().value_id, self.v_new.id)
        req = MCR.objects.get()
        self.assertEqual((req.status, req.reviewer_id, req.tl_reviewer_id), ('APPROVED', self.pm.id, self.mech_tl.id))
        # approving twice
        r = self.api(self.pm).post(f'{API}requests/{rid}/approve/', format='json')
        self.assertEqual(r.status_code, 409)

    def test_approve_creates_a_record_for_a_material_not_enriched_yet(self):
        rid = self.submit(self.emp1, code='1002')
        r = self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(ItemMaster.objects.filter(item_code_id='1002').exists())
        r = self.api(self.pm).post(f'{API}requests/{rid}/approve/', format='json')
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

    def test_me_tells_who_leads_a_team(self):
        self.assertTrue(self.api(self.mech_tl).get('/api/me/').json()['is_team_leader'])
        self.assertFalse(self.api(self.emp1).get('/api/me/').json()['is_team_leader'])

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
        for url in ('my-work/summary/', 'my-work/pending/', 'my-work/daily-production/', 'my-work/weekly-production/', 'my-work/analysis/',
                    'my-work/analysis/basic-text/', 'materials/'):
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
        self.api(self.admin).post(f'{API}requests/{rid}/approve/', {}, format='json')    # as TL
        self.assertEqual(self.summary(self.emp1), {'submitted': 1, 'total': 1})          # waiting for the PM
        self.assertEqual([r['status'] for r in self.mine(self.emp1, 'SENT')], ['PENDING_PM'])
        self.api(self.admin).post(f'{API}requests/{rid}/approve/', {}, format='json')    # as PM
        self.assertEqual(self.summary(self.emp1), {'completed': 1, 'total': 1})
        row, = self.mine(self.emp1, 'SENT')
        self.assertEqual((row['status'], row['reviewer_role']), ('APPROVED', 'Admin'))
        # every change is kept, with who did it
        events = self.api(self.emp1).get(f'{API}requests/{rid}/').json()['events']
        self.assertEqual([e['to_status'] for e in events if e['from_status'] != e['to_status']],
                         ['DRAFT', 'SUBMITTED', 'REJECTED', 'DRAFT', 'SUBMITTED', 'PENDING_PM', 'APPROVED'])
        self.assertTrue(all(e['actor_name'] and e['at'] for e in events))

    def test_pending_count_of_the_enrichment_queue(self):
        pending = lambda user=self.emp1: self.api(user).get(f'{API}my-work/pending/').json()['pending']
        decide = lambda rid, verb: self.api(self.admin).post(f'{API}requests/{rid}/{verb}/', {'remarks': 'x'}, format='json')
        self.assertEqual(pending(), 0)                           # materials without a class are not in the queue
        ItemSource.objects.update(classification_template=self.template)
        self.assertEqual(pending(), 2)
        self.save(self.emp1)                                     # a draft is still to be finished
        self.assertEqual(pending(), 2)
        rid = self.submit(self.emp1, complete=True)
        self.assertEqual((pending(), pending(self.emp2)), (1, 1))
        decide(rid, 'reject')                                    # returned: work again
        self.assertEqual(pending(), 2)
        self.submit(self.emp1, complete=True)
        decide(rid, 'approve')
        self.assertEqual(pending(), 1)                           # waiting for the PM
        decide(rid, 'approve')
        self.assertEqual((pending(), len(self.materials(self.emp1, status='COMPLETED'))), (1, 1))
        # approved, but not marked as completed: stays in the queue
        rid = self.submit(self.emp1, code='1002')
        self.assertEqual(pending(), 0)
        decide(rid, 'approve')
        decide(rid, 'approve')
        self.assertEqual(pending(), 1)
        # assigned-only team: the materials assigned to the user only
        Team.objects.filter(pk=self.mech.pk).update(assigned_only=True)
        self.assertEqual(pending(), 0)

    def production(self, user, date=None):
        r = self.api(user).get(f'{API}my-work/daily-production/', {'date': date} if date else {})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_daily_production(self):
        self.submit(self.emp1, code='1001')
        self.save(self.emp1, code='1002')                        # a draft: worked on, not completed
        d = self.production(self.emp1)
        self.assertEqual((d['target'], d['worked'], d['completed'], d['percent']), (50, 2, 1, 2))
        self.assertEqual([(r['material_code'], r['material_name'], r['class_name'], r['status']) for r in d['results']],
                         [('1002', 'GASKET NEW', 'GASKET', 'DRAFT'), ('1001', 'GASKET NEW', 'GASKET', 'SUBMITTED')])
        self.assertTrue(all(r['worked_at'].startswith(d['date']) for r in d['results']))
        for user in (self.emp2, self.mech_tl):                   # own work only
            self.assertEqual((self.production(user)['worked'], self.production(user)['completed']), (0, 0))

    def test_daily_production_by_date_counts_a_material_once(self):
        rid = self.submit(self.emp1)
        today = self.production(self.emp1)['date']
        for e in WorkflowEvent.objects.filter(request_id=rid):   # all of that was yesterday
            WorkflowEvent.objects.filter(pk=e.pk).update(at=e.at - timedelta(days=1))
        yesterday = str(MCR.objects.get(pk=rid).submitted_at.date() - timedelta(days=1))
        self.assertEqual(self.production(self.emp1)['results'], [])
        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'x'}, format='json')
        self.assertEqual(self.production(self.emp1)['worked'], 0)            # the TL's work, not the user's
        self.submit(self.emp1)                                               # corrected and sent again today
        d = self.production(self.emp1, today)
        self.assertEqual((d['worked'], d['completed']), (1, 0))
        d = self.production(self.emp1, yesterday)
        self.assertEqual((d['date'], d['worked'], d['completed']), (yesterday, 1, 1))
        for bad in ('nonsense', '2026-02-31'):
            self.assertEqual(self.api(self.emp1).get(f'{API}my-work/daily-production/', {'date': bad}).status_code, 400)

    # ---------- Weekly Production Summary; the week of Monday 2026-03-02 ----------

    def week(self, today, user=None, field='completed'):
        d = weekly_production(user or self.emp1, date.fromisoformat(today))
        self.assertEqual((d['project_code'], d['from'].weekday(), len(d['days'])), ('1100', 0, 6))
        return [day[field] for day in d['days']]

    def submitted_on(self, day, **kw):
        """A request of emp1 with its history moved to that day."""
        rid = self.submit(self.emp1, **kw)
        WorkflowEvent.objects.filter(request_id=rid).update(at=datetime.fromisoformat(f'{day}T10:00:00'))
        return rid

    def test_weekly_production_counts_the_current_week_only(self):
        self.submitted_on('2026-03-01', code='1001')             # Sunday of the week before
        rid = self.submitted_on('2026-03-02', code='1002')
        monday = [1, 0, 0, 0, 0, 0]
        self.assertEqual(self.week('2026-03-04'), monday)
        self.assertEqual(self.week('2026-03-08'), monday)         # on Sunday: the week that ends
        self.assertEqual(sum(self.week('2026-03-09')), 0)
        self.assertEqual(sum(self.week('2026-03-04', self.emp2)), 0)
        # returned and sent again on another day: not counted twice
        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'x'}, format='json')
        before = set(WorkflowEvent.objects.values_list('id', flat=True))
        self.submit(self.emp1, code='1002')
        WorkflowEvent.objects.exclude(id__in=before).update(at=datetime(2026, 3, 4, 9))
        self.assertEqual(self.week('2026-03-04'), monday)

    def test_weekly_production_is_daily_production_of_each_day(self):
        UserDailyTarget.objects.create(user=self.emp1, date=date(2026, 3, 5), target=3, is_set=True)      # Thursday
        self.submitted_on('2026-03-02', code='1001')
        self.submitted_on('2026-03-07', code='1002')             # Saturday
        self.assertEqual(self.week('2026-03-08', field='target'), [50, 50, 50, 3, 3, 3])
        self.assertEqual(self.week('2026-03-08', field='percent'), [2, 0, 0, 0, 0, 33])
        days = [self.production(self.emp1, f'2026-03-0{n}') for n in range(2, 8)]
        for field in ('completed', 'target', 'percent'):
            self.assertEqual(self.week('2026-03-08', field=field), [d[field] for d in days], field)

    def test_daily_production_leaves_out_withdrawn_requests(self):
        self.save(self.emp1)
        self.api(self.emp1).post(f'{API}requests/{MCR.objects.get().id}/withdraw/', format='json')
        self.assertEqual(self.production(self.emp1)['worked'], 0)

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
        self.assertEqual(row['company_code'], 'C1')
        mfr = ManufacturerDetails.objects.first() or ManufacturerDetails.objects.create()
        ManufacturerReferenceDetails.objects.create(material_number_id='1002', manufacturer=mfr,
                                                    manufacturer_part_number='AX-100')
        self.assertEqual(set(self.materials(self.emp1, part_number='x-1')), {'1002'})

    def test_search_total_on_every_page(self):
        for page, rows in ((1, 1), (2, 1), (3, 0)):
            r = self.api(self.emp1).get(f'{API}materials/', {'search': '100', 'page': page, 'page_size': 1}).json()
            self.assertEqual((r['count'], len(r['results'])), (2, rows))


class ClassRoutingAndPMTests(WorkflowTestCase):
    """Material classes owned by a team, and the Project Manager's final approval."""

    def setUp(self):
        super().setUp()
        pipe = NounMaster.objects.create(noun_name='PIPE')
        breaker = NounMaster.objects.create(noun_name='BREAKER')
        metallic = ModifierMaster.objects.create(modifier_name='METALLIC')
        circuit = ModifierMaster.objects.create(modifier_name='CIRCUIT')
        ClassificationMaster.objects.create(template_id=2001, noun=pipe, modifier1=metallic)
        ClassificationMaster.objects.create(template_id=2002, noun=breaker, modifier1=circuit)
        TeamMaterialClass.objects.create(team=self.mech, noun=pipe, modifier1=metallic)
        TeamMaterialClass.objects.create(team=self.elec, noun=breaker, modifier1=circuit)

    def test_class_goes_to_its_teams_tl_only(self):
        rid = self.submit(self.emp1, template_id=2001)           # MECH member, MECH class
        self.assertEqual(MCR.objects.get(pk=rid).team_id, self.mech.id)
        self.assertEqual(self.dashboard(self.mech_tl).json()['count'], 1)
        for tl in (self.elec_tl, self.inst_tl):
            self.assertEqual(self.dashboard(tl, 'ALL').json()['count'], 0)
            self.assertEqual(self.api(tl).get(f'{API}requests/{rid}/').status_code, 404)

    def test_another_teams_class_is_blocked(self):
        r = self.save(self.emp1, template_id=2002)                # MECH member, ELEC class
        self.assertEqual((r.status_code, r.json()['code']), (403, 'other_team'))
        self.assertIn('BREAKER, CIRCUIT', r.json()['error'])
        self.assertFalse(MCR.objects.exists())

    def test_class_no_team_owns_goes_to_the_authors_tl(self):
        rid = self.submit(self.emp3)                              # GASKET: not assigned to a team
        self.assertEqual(MCR.objects.get(pk=rid).team_id, self.elec.id)

    def test_only_the_pm_decides_after_the_tl(self):
        rid = self.submit(self.emp1)
        # nothing for the PM before the TL approved
        self.assertEqual(self.api(self.pm).get(f'{API}pm/requests/').json()['count'], 0)
        self.assertEqual(self.api(self.pm).post(f'{API}requests/{rid}/approve/').status_code, 404)
        self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', format='json')
        # the TL has decided: only the PM can now
        self.assertEqual(self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/').status_code, 404)
        self.assertEqual(self.api(self.emp2).post(f'{API}requests/{rid}/approve/').status_code, 404)
        self.assertEqual(self.dashboard(self.mech_tl, 'PENDING_PM').json()['count'], 1)
        pending = self.api(self.pm).get(f'{API}pm/requests/').json()
        self.assertEqual((pending['count'], pending['results'][0]['tl_reviewer_name']), (1, 'Mechtl'))
        self.assertEqual(self.api(self.pm).get(f'{API}pm/summary/').json()['pending'], 1)
        self.assertTrue(self.api(self.pm).get(f'{API}requests/{rid}/').json()['can_review'])
        # PM dashboard is for PMs (and admins) only
        for user in (self.emp1, self.mech_tl):
            self.assertEqual(self.api(user).get(f'{API}pm/requests/').status_code, 403)
        self.assertEqual(self.api(self.admin).get(f'{API}pm/requests/').status_code, 200)
        self.assertTrue(self.api(self.pm).get(f'{API}me/').json()['is_project_manager'])

    def test_pm_rejection_returns_to_the_author_and_resubmission_starts_at_the_tl(self):
        rid = self.submit(self.emp1)
        self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', {'remarks': 'ok'}, format='json')
        r = self.api(self.pm).post(f'{API}requests/{rid}/reject/', {'remarks': 'check rating'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET OLD')
        row, = self.api(self.emp1).get(f'{API}my-requests/', {'status': 'REJECTED'}).json()['results']
        self.assertEqual((row['reviewer_name'], row['reviewer_role'], row['remarks']),
                         ('Pm', 'Project Manager', 'check rating'))
        self.save(self.emp1, submit=True)
        req = MCR.objects.get()
        self.assertEqual((req.status, req.team_id, req.tl_reviewer_id, req.tl_remarks), ('SUBMITTED', self.mech.id, None, ''))
        actions = list(req.events.order_by('id').values_list('action', flat=True))
        self.assertEqual(actions, ['SAVED', 'SUBMITTED', 'TL_APPROVED', 'REJECTED', 'SAVED', 'RESUBMITTED'])

    def test_pm_sees_the_history_of_requests_that_reached_them(self):
        rid = self.submit(self.emp1)
        self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', format='json')
        events = self.api(self.pm).get(f'{API}history/').json()
        self.assertEqual({e['action'] for e in events['results']}, {'SUBMITTED', 'TL_APPROVED'})


class PMRejectionNotificationTests(WorkflowTestCase):
    """The PM rejects: the team's TL is told the Material Code and the rejection notes. Nothing else changes."""

    def notifications(self, user):
        return self.api(user).get(f'{API}notifications/').json()

    def pm_rejects(self, author=None, notes='check rating', **kw):
        rid = self.submit(author or self.emp1, **kw)
        self.api(self.admin).post(f'{API}requests/{rid}/approve/', format='json')
        r = self.api(self.pm).post(f'{API}requests/{rid}/reject/', {'remarks': notes}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return rid

    def test_only_the_teams_tl_gets_code_and_notes(self):
        self.pm_rejects()                       # approved by an admin for the TL: still the MECH TL's notification
        data = self.notifications(self.mech_tl)
        self.assertEqual((data['unread'], data['is_team_leader']), (1, True))
        row, = data['results']
        self.assertEqual(set(row), {'id', 'material_code', 'rejection_notes', 'is_read'})
        self.assertEqual((row['material_code'], row['rejection_notes'], row['is_read']), ('1001', 'check rating', False))
        for user in (self.elec_tl, self.inst_tl, self.emp1, self.pm, self.admin):
            self.assertEqual(self.notifications(user)['results'], [])
        # the request is back with its author, as before
        self.assertEqual(self.api(self.emp1).get(f'{API}my-requests/', {'status': 'REJECTED'}).json()['count'], 1)

    def test_no_notification_for_other_decisions(self):
        rid = self.submit(self.emp1)
        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'no'}, format='json')    # TL rejects
        rid = self.submit(self.emp3, code='1002')
        self.api(self.elec_tl).post(f'{API}requests/{rid}/approve/', format='json')
        self.assertEqual(self.api(self.pm).post(f'{API}requests/{rid}/reject/', {}, format='json').status_code, 400)
        self.assertEqual(self.api(self.pm).post(f'{API}requests/{rid}/approve/', format='json').status_code, 200)
        self.assertFalse(TLNotification.objects.exists())

    def test_notes_are_kept_and_only_own_ones_can_be_marked_read(self):
        self.pm_rejects(notes='first')
        self.pm_rejects(notes='second')
        rows = self.notifications(self.mech_tl)['results']
        self.assertEqual([r['rejection_notes'] for r in rows], ['second', 'first'])
        url, body = f'{API}notifications/', {'ids': [rows[0]['id']]}
        self.api(self.elec_tl).post(url, body, format='json')
        self.assertEqual(self.notifications(self.mech_tl)['unread'], 2)
        self.assertEqual(self.api(self.mech_tl).post(url, body, format='json').json(), {'unread': 1})
        self.assertEqual(self.api(self.mech_tl).post(url, {'ids': 'x'}, format='json').status_code, 400)

    def test_a_failed_notification_never_stops_the_rejection(self):
        with mock.patch.object(TLNotification.objects, 'create', side_effect=DatabaseError('down')), \
                self.assertLogs('workflow.services', 'ERROR'):
            rid = self.pm_rejects()
        self.assertEqual(MCR.objects.get(pk=rid).status, MCR.REJECTED)


class UserTeamSyncTests(WorkflowTestCase):
    """User Management "Team" is the user's team in Team Management, and the other way round."""

    def setUp(self):
        super().setUp()
        page, _ = Page.objects.get_or_create(route='user-management', defaults={'name': 'User Management'})

    def patch(self, user, **data):
        return self.api(self.admin).patch(f'/api/users/{user.id}/', data, format='json')

    def test_team_in_user_management_moves_the_membership(self):
        self.emp1.refresh_from_db()
        self.assertEqual(self.emp1.team, 'Mechanical')            # set by Team Management (setUp)
        r = self.patch(self.emp1, team='Electrical')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(TeamMembership.objects.get(user=self.emp1).team_id, self.elec.id)
        r = self.patch(self.emp1, team='')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(TeamMembership.objects.filter(user=self.emp1).exists())

    def test_team_management_updates_the_user(self):
        self.api(self.admin).delete(f'{API}teams/{self.mech.id}/members/{self.emp2.id}/')
        self.emp2.refresh_from_db()
        self.assertEqual(self.emp2.team, '')

    def test_a_team_leader_cannot_get_a_team(self):
        r = self.patch(self.mech_tl, team='Instrument')
        self.assertEqual(r.status_code, 400)
        self.assertIn('team', r.json())
        self.mech_tl.refresh_from_db()
        self.assertEqual(self.mech_tl.team, 'Mechanical')         # rolled back: still the team they lead

    def test_team_leader_role_becomes_the_teams_tl(self):
        tl_role, _ = Role.objects.get_or_create(name='Team Leader')
        new_tl = User.objects.create_user('newtl', password='x', role=tl_role)
        r = self.patch(new_tl, team='Instrument')                 # INST already has a TL
        self.assertEqual(r.status_code, 400)
        self.assertIn('already has a Team Leader', str(r.json()['team']))
        self.api(self.admin).post(f'{API}teams/{self.inst.id}/leader/', {'user_id': None}, format='json')
        self.insttl = User.objects.get(pk=self.inst_tl.pk)
        self.assertEqual(self.insttl.team, '')                    # no longer leads it
        r = self.patch(new_tl, team='Instrument')
        self.assertEqual(r.status_code, 200, r.content)
        self.inst.refresh_from_db()
        self.assertEqual(self.inst.leader_id, new_tl.id)
        self.assertFalse(TeamMembership.objects.filter(user=new_tl).exists())
        self.patch(new_tl, team='')
        self.inst.refresh_from_db()
        self.assertIsNone(self.inst.leader_id)

    def test_django_admin_team_is_synced_too(self):
        from types import SimpleNamespace
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        model_admin = site._registry[User]
        request = RequestFactory().post('/')
        request.user = self.admin
        request._messages = mock.MagicMock()
        self.emp2.team = 'Instrument'
        model_admin.save_model(request, self.emp2, SimpleNamespace(changed_data=['team'],
                                                                   initial={'team': 'Mechanical'}), True)
        self.assertEqual(TeamMembership.objects.get(user=self.emp2).team_id, self.inst.id)


class TeamClassVisibilityTests(WorkflowTestCase):
    """Team members and Team Leaders see, open and submit only the material classes of their team."""
    restrict_classes = True

    def setUp(self):
        super().setUp()
        pipe = NounMaster.objects.create(noun_name='PIPE')
        metallic = ModifierMaster.objects.create(modifier_name='METALLIC')
        ClassificationMaster.objects.create(template_id=2001, noun=pipe, modifier1=metallic)
        TeamMaterialClass.objects.create(team=self.mech, noun=pipe, modifier1=metallic)
        # 1001 stays GASKET (no team owns it), 1002 becomes PIPE METALLIC (Mechanical)
        ItemSource.objects.filter(material_code='1001').update(classification_template=self.template)
        ItemSource.objects.filter(material_code='1002').update(classification_template_id=2001)
        for route in ('all-materials', 'item-master-2'):
            page, _ = Page.objects.get_or_create(route=route, defaults={'name': route})
            RolePermission.objects.update_or_create(role=self.role, page=page, defaults={'can_view': True})
        self.pipe = pipe

    def class_names(self, user):
        r = self.api(user).get('/api/class-dropdown/')
        self.assertEqual(r.status_code, 200, r.content)
        return {c['class_name'] for c in r.json()}

    def nouns(self, user, page=True):
        params = {'level': 'noun', **({'page': 'im'} if page else {})}
        return {n['noun__noun_name'] for n in self.api(user).get('/api/cv-dropdown/', params).json()}

    def test_class_lists_show_the_teams_classes_only(self):
        self.assertEqual(self.class_names(self.emp1), {'PIPE METALLIC'})
        self.assertEqual(self.class_names(self.mech_tl), {'PIPE METALLIC'})       # TL: the team they lead
        self.assertEqual(self.class_names(self.emp3), set())                     # ELEC owns no class here
        self.assertEqual(self.class_names(self.admin), {'GASKET', 'PIPE METALLIC'})
        self.assertEqual(self.nouns(self.emp1), {'PIPE'})
        self.assertIn('GASKET', self.nouns(self.admin))
        # outside Material Enrichment (Classification Value screens) the lists are unchanged
        params = {'level': 'noun', 'source': 1}
        everyone = [self.api(u).get('/api/cv-dropdown/', params).json() for u in (self.emp1, self.admin)]
        self.assertEqual(everyone[0], everyone[1])
        self.assertIn('GASKET', {n['noun__noun_name'] for n in everyone[0]})

    def test_all_materials_shows_the_teams_materials_only(self):
        rows = self.api(self.emp1).get(f'{API}materials/').json()['results']
        self.assertEqual({r['material_code'] for r in rows}, {'1002'})
        rows = self.api(self.admin).get(f'{API}materials/').json()['results']
        self.assertEqual({r['material_code'] for r in rows}, {'1001', '1002'})

    def test_another_class_cannot_be_opened_or_submitted(self):
        r = self.api(self.emp1).get('/api/im-dropdown/', {'item_code': '1001', 'template_id': 1001})
        self.assertEqual(r.status_code, 403)
        r = self.api(self.emp1).get('/api/im-dropdown/', {'item_code': '1002', 'template_id': 2001})
        self.assertEqual(r.status_code, 200, r.content)
        r = self.save(self.emp1)                                                 # GASKET
        self.assertEqual((r.status_code, r.json()['error']), (403, 'This material class is not assigned to your team.'))
        self.assertFalse(MCR.objects.exists())
        self.assertEqual(self.save(self.emp1, code='1002', template_id=2001).status_code, 200)

    @override_settings(WORKFLOW_ENFORCED=True)
    def test_team_leader_saves_only_the_teams_classes(self):
        r = self.api(self.mech_tl).put('/api/im-dropdown/', self.payload(), format='json')       # GASKET
        self.assertEqual(r.status_code, 403)
        self.master.refresh_from_db()
        self.assertEqual(self.master.short_desc, 'GASKET OLD')
        self.assertEqual(self.api(self.admin).put('/api/im-dropdown/', self.payload(), format='json').status_code, 200)

    def test_users_without_a_team_are_not_restricted(self):
        loner = User.objects.create_user('loner', password='x', role=self.role)
        self.assertEqual(self.class_names(loner), {'GASKET', 'PIPE METALLIC'})


class DisciplineFixture(WorkflowTestCase):
    """MECH / ELECT discipline teams, 5 MECH bearings (template 3001) and 1 ELECT material, with API helpers."""

    def setUp(self):
        super().setUp()
        from workflow.models import ClassAssignment, MaterialAssignment
        self.CA, self.MA = ClassAssignment, MaterialAssignment
        self.elect = DisciplineMaster.objects.create(discipline='ELECT')
        Team.objects.filter(pk=self.mech.pk).update(discipline=self.disc)          # MECH
        Team.objects.filter(pk=self.elec.pk).update(discipline=self.elect)
        self.mech.refresh_from_db(); self.elec.refresh_from_db()
        bearing = NounMaster.objects.create(noun_name='BEARING')
        ClassificationMaster.objects.create(template_id=3001, noun=bearing)
        mk = lambda code, disc, tid: ItemSource.objects.create(
            material_code=code, short_desc=f'SRC {code}', uom=self.uom, discipline=disc,
            material_group=self.group, company_code='C1', classification_template_id=tid)
        ItemSource.objects.filter(material_code__in=['1001', '1002']).update(classification_template_id=1001)
        for code in ('3001', '3002', '3003', '3004', '3005'):
            mk(code, self.disc, 3001)                                   # 5 MECH bearings
        mk('5001', self.elect, 1001)                                    # 1 ELECT gasket
        from django.core.cache import cache
        cache.clear()
        for route in ('item-master-2', 'all-materials'):
            page, _ = Page.objects.get_or_create(route=route, defaults={'name': route})
            RolePermission.objects.update_or_create(role=self.role, page=page, defaults={'can_view': True})

    def codes(self, user):
        from workflow import services
        return set(services.materials(user).values_list('material_code', flat=True))

    def overview(self, user, team=None):
        r = self.api(user).get(f'{API}class-assignment/', {'team': (team or self.mech).id})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def full(self, user, tids, assignee, team=None):
        return self.api(user).post(f'{API}class-assignment/full/', {
            'team': (team or self.mech).id, 'template_ids': tids, 'user_id': assignee.id}, format='json')

    def split(self, user, tid, allocations, team=None):
        return self.api(user).post(f'{API}class-assignment/split/', {
            'team': (team or self.mech).id, 'template_id': tid,
            'allocations': [{'user_id': u.id, 'count': c} for u, c in allocations]}, format='json')



class WorkAnalysisTests(DisciplineFixture):
    """The four analysis containers of My Work: each has its own rule, own work only."""

    def setUp(self):
        super().setUp()
        RolePermission.objects.update_or_create(role=self.role, page=Page.objects.get(route='my-work'),
                                                defaults={'can_view': True})
        # GASKET (1001): TYPE and SIZE mandatory, COLOUR optional, ADDITIONAL INFORMATION-1 never counted
        mk = lambda name: AttributeMaster.objects.create(attribute_value=name)
        self.size, self.colour, self.extra = mk('SIZE'), mk('COLOUR'), mk('ADDITIONAL INFORMATION-1')
        for seq, (attr, mandatory) in enumerate(((self.attr, True), (self.size, True), (self.colour, False),
                                                 (self.extra, True)), 1):
            ClassificationMasterAttribute.objects.create(template=self.template, attribute=attr, sequence_number=seq,
                                                         mandatory=mandatory)
        self.dash = ValueMaster.objects.create(item_value_description='---', item_value_abbreviation='---')
        ItemSource.objects.filter(material_code='1002').update(basic_text='client  text')

    def work(self, code, values, submit=False, user=None, basic_text='', **kw):
        body = self.payload(code=code, **kw)
        body['enriched_data']['attributes'] = [{'attribute': a.id, 'value_id': v and v.id, 'sequence_number': i}
                                               for i, (a, v) in enumerate(values.items(), 1)]
        body['enriched_data']['basic_text'] = basic_text
        r = self.api(user or self.emp1).post(f'{API}requests/save/', {**body, 'submit': submit}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()['id']

    def get(self, category, user=None, **params):
        r = self.api(user or self.emp1).get(f'{API}my-work/analysis/{category}/', params)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def figures(self, category, **kw):
        d = self.get(category, **kw)
        return d['count'], d['done'], d['base']

    def test_missing_and_mandatory(self):
        full = {self.attr: self.v_new, self.size: self.v_new, self.colour: self.v_new}
        self.work('1001', {**full, self.colour: None})                       # only an optional one is missing
        self.work('1002', {self.attr: self.v_new, self.size: self.dash})     # placeholder; COLOUR has no row
        d = self.get('missing-attributes')
        self.assertEqual({r['material_code']: [(m['attribute'], m['mandatory'], m['value']) for m in r['missing']]
                          for r in d['results']},
                         {'1001': [('COLOUR', False, '')], '1002': [('SIZE', True, '---'), ('COLOUR', False, '')]})
        row = next(r for r in d['results'] if r['material_code'] == '1002')
        self.assertEqual((row['material_name'], row['class_name'], row['status'], row['filled'], row['attributes']),
                         ('GASKET NEW', 'GASKET', 'DRAFT', 1, 3))
        d = self.get('mandatory-pending')
        self.assertEqual([(r['material_code'], [m['attribute'] for m in r['missing']]) for r in d['results']],
                         [('1002', ['SIZE'])])
        self.assertEqual((d['count'], d['done'], d['base']), (1, 1, 2))
        self.work('1002', {self.attr: self.dash})                            # nothing filled in: not "partly"
        self.assertEqual(self.figures('mandatory-pending'), (0, 1, 1))
        self.work('1001', full)
        self.assertEqual(self.figures('missing-attributes'), (1, 1, 2))

    def client_copy(self, code='1002'):
        """What the editor sends for a material saved as received: the client's data, "Existing Data" as source."""
        src = ItemSource.objects.get(material_code=code)
        body = self.payload(code=code, short_desc=src.short_desc, po_text=src.po_text or '')
        e = body['enriched_data']
        e['basic_text'] = src.basic_text or ''
        e['attributes'] = [{'attribute': self.attr.id, 'value_id': self.v_old.id, 'datasource': self.existing.id},
                           {'attribute': self.size.id, 'value_id': None, 'datasource': None}]
        body['enriched_mf_data'] = [{'uuid': 1, 'manufacturer': self.mfr.id, 'manufacturer_part_number': 'AX-1',
                                     'hers_number': None, 'tag_number': 'T1'}]
        return body

    def send(self, body, submit=True):
        r = self.api(self.emp1).post(f'{API}requests/save/', {**body, 'submit': submit}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()['id']

    def client_data(self):
        """1002 as received: TYPE = OLD and one manufacturer reference."""
        self.existing, _ = DataSourceMaster.objects.get_or_create(dataSource_value='Existing Data')
        self.mfr = ManufacturerDetails.objects.create()
        ManufacturerReferenceDetails.objects.create(material_number_id='1002', manufacturer=self.mfr,
                                                    manufacturer_part_number='AX-1', tag_number='T1')
        cv = ClassificationValue.objects.create(item_code_id='1002', template_id=1001, noun=self.noun)
        ClassificationValueAttribute.objects.create(template=cv, attribute=self.attr, value=self.v_old, sequence_number=1)

    def test_unchanged_submission(self):
        self.client_data()
        rid = self.send(self.client_copy(), submit=False)
        self.assertEqual(self.figures('unchanged-submissions'), (0, 0, 0))       # a draft is not submitted
        self.send(self.client_copy())
        d = self.get('unchanged-submissions')
        self.assertEqual((d['count'], d['done'], d['base']), (1, 1, 1))
        row, = d['results']
        self.assertEqual((row['material_code'], row['material_name'], row['class_name'], row['status']),
                         ('1002', 'SRC 1002', 'GASKET', 'SUBMITTED'))
        self.work('1001', {}, submit=True)                                       # description and texts changed
        self.assertEqual(self.figures('unchanged-submissions'), (1, 1, 2))
        # returned and being corrected: what was submitted still counts; sent again with a change: no longer
        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'x'}, format='json')
        body = self.client_copy()
        body['enriched_data']['short_desc'] = 'CORRECTED'
        self.send(body, submit=False)
        d = self.get('unchanged-submissions')
        self.assertEqual([(r['material_name'], r['status']) for r in d['results']], [('SRC 1002', 'DRAFT')])
        self.send(body)
        self.assertEqual(self.figures('unchanged-submissions'), (0, 0, 2))

    def test_any_change_is_not_an_unchanged_submission(self):
        self.client_data()
        rid = self.send(self.client_copy())
        event = WorkflowEvent.objects.get(request_id=rid, action='SUBMITTED')

        def count(change):
            body = self.client_copy()
            change(body['enriched_data'], body['enriched_mf_data'])
            WorkflowEvent.objects.filter(pk=event.pk).update(payload=body)
            return self.figures('unchanged-submissions')[0]

        self.assertEqual(count(lambda e, mf: None), 1)
        self.assertEqual(count(lambda e, mf: e.update(basic_text='client  text\r\n')), 1)   # line ending only
        other = ManufacturerDetails.objects.create(manufacturer_code='2', manufacturer_name='OTHER')
        web = DataSourceMaster.objects.create(dataSource_value='Some Web')
        for name, change in {
            'description': lambda e, mf: e.update(short_desc='NEW'),
            'company code': lambda e, mf: e.update(company_code='C2'),
            'basic text': lambda e, mf: e.update(basic_text='client text'),
            'po text': lambda e, mf: e.update(po_text='x'),
            'inspection text': lambda e, mf: e.update(inspection_text='x'),
            'internal comments': lambda e, mf: e.update(internal_comments='x'),
            'uom': lambda e, mf: e.update(uom=0),
            'value': lambda e, mf: e['attributes'][0].update(value_id=self.v_new.id),
            'value removed': lambda e, mf: e['attributes'][0].update(value_id=None),
            'value added': lambda e, mf: e['attributes'][1].update(value_id=self.v_new.id),
            'url': lambda e, mf: e['attributes'][0].update(dataURL='http://x'),
            'source': lambda e, mf: e['attributes'][0].update(datasource=web.id),
            'part number': lambda e, mf: mf[0].update(manufacturer_part_number='AX-2'),
            'manufacturer': lambda e, mf: mf[0].update(manufacturer=other.id),
            'tag': lambda e, mf: mf[0].update(tag_number=''),
            'reference removed': lambda e, mf: mf.clear(),
            'reference added': lambda e, mf: mf.append(dict(mf[0])),
        }.items():
            self.assertEqual(count(change), 0, name)

    def test_basic_text(self):
        """Every submitted code with a Basic Text counts, changed or not; once per code."""
        rid = self.work('1002', {}, submit=True, basic_text='client  text')  # the client's text as it was
        self.assertEqual(self.figures('basic-text'), (1, 1, 1))
        self.work('1001', {}, basic_text='better')
        self.assertEqual(self.figures('basic-text'), (1, 1, 2))              # a draft is not submitted
        self.work('1001', {}, submit=True, basic_text='better')
        d = self.get('basic-text')
        self.assertEqual((d['count'], d['done'], d['base']), (2, 2, 2))
        self.assertEqual({(r['material_code'], r['basic_text'], r['status']) for r in d['results']},
                         {('1001', 'better', 'SUBMITTED'), ('1002', 'client  text', 'SUBMITTED')})
        self.api(self.mech_tl).post(f'{API}requests/{rid}/reject/', {'remarks': 'x'}, format='json')
        self.work('1002', {}, basic_text='client  text')                     # returned, being corrected
        self.assertEqual(self.figures('basic-text'), (2, 2, 2))
        self.work('1002', {}, submit=True, basic_text='client  text')        # sent again: still one code
        self.assertEqual(self.figures('basic-text'), (2, 2, 2))
        self.work('3001', {}, submit=True, template_id=3001)                 # no Basic Text at all
        self.assertEqual(self.figures('basic-text'), (2, 2, 2))

    def test_dates_and_summary(self):
        a, b = self.work('1001', {self.attr: self.v_new}), self.work('1002', {self.attr: self.v_new})
        today = MCR.objects.get(pk=b).created_at.date()
        yesterday = today - timedelta(days=1)
        for model, field in ((WorkflowEvent.objects.filter(request_id=a), 'at'), (MCR.objects.filter(pk=a), 'created_at')):
            for o in model:
                model.model.objects.filter(pk=o.pk).update(**{field: getattr(o, field) - timedelta(days=1)})
        for category in ('missing-attributes', 'mandatory-pending'):
            d = self.get(category, date=str(yesterday))
            self.assertEqual((d['date'], d['count'], [r['material_code'] for r in d['results']]),
                             (str(yesterday), 1, ['1001']), category)
            self.assertEqual([(x['date'], x['count'], x['base']) for x in d['by_date']],
                             [(str(today), 1, 1), (str(yesterday), 1, 1)])
            self.assertEqual([r['material_code'] for r in self.get(category)['results']], ['1002', '1001'])
            self.assertEqual(self.figures(category, date='2020-01-01'), (0, 0, 0))
        counts = self.api(self.emp1).get(f'{API}my-work/analysis/').json()
        self.assertEqual({k: v['count'] for k, v in counts.items()},
                         {'missing-attributes': 2, 'unchanged-submissions': 0, 'basic-text': 0, 'mandatory-pending': 2})
        self.assertEqual({v['base'] for v in self.api(self.emp2).get(f'{API}my-work/analysis/').json().values()}, {0})
        for url, code in (('nonsense/', 404), ('basic-text/?date=2026-02-31', 400), ('basic-text/?date=x', 400)):
            self.assertEqual(self.api(self.emp1).get(f'{API}my-work/analysis/{url}').status_code, code)

    def test_withdrawn_is_left_out(self):
        rid = self.work('1001', {self.attr: self.v_new})
        self.api(self.emp1).post(f'{API}requests/{rid}/withdraw/', format='json')
        self.assertEqual({v['base'] for v in self.api(self.emp1).get(f'{API}my-work/analysis/').json().values()}, {0})


class DisciplineAndClassAssignmentTests(DisciplineFixture):
    """Discipline TLs see their discipline only and assign its classes (Fully Assigned / Split) to their team."""

    # ---- discipline visibility

    def test_tl_sees_only_their_discipline_admin_and_pm_see_all(self):
        mech = {'1001', '1002', '3001', '3002', '3003', '3004', '3005'}
        self.assertEqual(self.codes(self.mech_tl), mech)
        self.assertEqual(self.codes(self.elec_tl), {'5001'})
        self.assertEqual(self.codes(self.admin), mech | {'5001'})
        self.assertEqual(self.codes(self.pm), mech | {'5001'})

    def test_tl_cannot_open_or_save_another_disciplines_material(self):
        r = self.api(self.elec_tl).get('/api/im-dropdown/', {'item_code': '1001', 'template_id': 1001})
        self.assertEqual((r.status_code, r.json()['error']), (403, 'This material belongs to another discipline.'))
        self.assertEqual(self.api(self.elec_tl).get('/api/im-dropdown/', {'item_code': '5001', 'template_id': 1001})
                         .status_code, 200)
        r = self.api(self.elec_tl).put('/api/im-dropdown/', self.payload(), format='json')     # 1001 = MECH
        self.assertEqual(r.status_code, 403)
        names = {c['class_name'] for c in self.api(self.elec_tl).get('/api/class-dropdown/').json()}
        self.assertEqual(names, {'GASKET'})                                  # no BEARING: no ELECT bearings
        self.assertEqual({c['class_name'] for c in self.api(self.mech_tl).get('/api/class-dropdown/').json()},
                         {'GASKET', 'BEARING'})

    # ---- Fully Assigned

    def test_fully_assigned_gives_the_whole_class_once(self):
        r = self.full(self.mech_tl, [3001], self.emp1)
        self.assertEqual((r.status_code, r.json()['assigned']), (200, 5), r.content)
        self.assertEqual(self.MA.objects.filter(user=self.emp1).count(), 5)
        cls = {c['template_id']: c for c in self.overview(self.mech_tl)['classes']}[3001]
        self.assertEqual((cls['state'], cls['assigned'], cls['remaining']), ('FULL', 5, 0))
        r = self.full(self.mech_tl, [3001], self.emp2)                       # already assigned
        self.assertEqual((r.status_code, r.json()['code']), (409, 'assigned'))
        self.assertEqual(self.MA.objects.count(), 5)
        self.assertEqual(self.full(self.mech_tl, [3001], self.emp3).status_code, 400)   # not in the team

    # ---- Split

    def test_split_counts_remaining_and_never_over_assigns(self):
        r = self.split(self.mech_tl, 3001, [(self.emp1, 2), (self.emp2, 2)])
        self.assertEqual((r.status_code, r.json()['assigned']), (200, 4), r.content)
        data = self.overview(self.mech_tl)
        cls = {c['template_id']: c for c in data['classes']}[3001]
        self.assertEqual((cls['state'], cls['assigned'], cls['remaining']), ('SPLIT', 4, 1))
        r = self.split(self.mech_tl, 3001, [(self.emp1, 2)])                 # only 1 left
        self.assertEqual((r.status_code, r.json()['code']), (409, 'too_many'))
        self.assertEqual(self.split(self.mech_tl, 3001, [(self.emp1, 0)]).status_code, 400)
        # no material twice
        codes = list(self.MA.objects.values_list('item_code_id', flat=True))
        self.assertEqual(len(codes), len(set(codes)))
        s = data['summary']
        self.assertEqual((s['total_materials'], s['assigned_materials'], s['remaining_materials'],
                          s['split_classes'], s['fully_assigned_classes']), (7, 4, 3, 1, 0))
        users = {u['user_name']: u['materials'] for u in data['users']}
        self.assertEqual((users['Emp1'], users['Emp2']), (2, 2))
        # Fully Assigned refuses a partly split class; removing an assignment frees its materials
        self.assertEqual(self.full(self.mech_tl, [3001], self.emp1).status_code, 409)
        first = cls['allocations'][0]['id']
        r = self.api(self.mech_tl).delete(f'{API}class-assignment/{first}/?team={self.mech.id}')
        self.assertEqual(r.status_code, 204)
        self.assertEqual({c['template_id']: c for c in self.overview(self.mech_tl)['classes']}[3001]['remaining'], 3)
        actions = list(WorkflowEvent.objects.filter(action__startswith='CLASS_').values_list('action', flat=True))
        self.assertEqual(sorted(actions), ['CLASS_ASSIGNED', 'CLASS_ASSIGNED', 'CLASS_UNASSIGNED'])

    # ---- who may do what

    def test_only_the_teams_tl_manages_admin_and_pm_view_only(self):
        self.assertEqual(self.full(self.elec_tl, [3001], self.emp1).status_code, 404)    # not their team
        self.assertEqual(self.api(self.elec_tl).get(f'{API}class-assignment/', {'team': self.mech.id}).status_code,
                         404)
        self.assertEqual(self.api(self.emp1).get(f'{API}class-assignment/').status_code, 404)
        for viewer in (self.admin, self.pm):
            data = self.overview(viewer)
            self.assertFalse(data['can_manage'])
            self.assertEqual({t['code'] for t in data['teams']}, {'MECH', 'ELEC'})
            self.assertEqual(self.full(viewer, [3001], self.emp1).status_code, 403)
        self.assertTrue(self.overview(self.mech_tl)['can_manage'])
        self.assertEqual({t['code'] for t in self.overview(self.mech_tl)['teams']}, {'MECH'})


    # ---- completed materials: not counted as open, never handed out, listed by "View Items"

    def _complete_some(self):
        """3005 completed (ClassificationValue), 3004 completed (ItemMaster, no ClassificationValue),
        3003 has an incomplete ClassificationValue (still open)."""
        bearing = ClassificationMaster.objects.get(template_id=3001).noun
        ClassificationValue.objects.create(template_id=3001, noun=bearing, item_code_id='3005', isCompleted=True)
        ClassificationValue.objects.create(template_id=3001, noun=bearing, item_code_id='3003', isCompleted=False)
        ItemMaster.objects.create(template=self.template, noun=self.noun, item_code_id='3004', short_desc='DONE',
                                  uom=self.uom, discipline=self.disc, material_group=self.group, company_code='C1',
                                  isCompleted=True)

    def test_completed_materials_are_counted_and_never_assigned(self):
        self._complete_some()
        cls = {c['template_id']: c for c in self.overview(self.mech_tl)['classes']}[3001]
        self.assertEqual((cls['total'], cls['completed'], cls['assigned'], cls['remaining']), (5, 2, 0, 3))
        r = self.split(self.mech_tl, 3001, [(self.emp1, 2), (self.emp2, 2)])     # only 3 open
        self.assertEqual((r.status_code, r.json()['code']), (409, 'too_many'))
        r = self.split(self.mech_tl, 3001, [(self.emp1, 2), (self.emp2, 1)])
        self.assertEqual((r.status_code, r.json()['assigned']), (200, 3), r.content)
        self.assertEqual(set(self.MA.objects.values_list('item_code_id', flat=True)), {'3001', '3002', '3003'})
        s = self.overview(self.mech_tl)['summary']
        self.assertEqual((s['completed_materials'], s['remaining_materials']), (2, 2))   # + 1001, 1002 (other class)
        # an assigned material completed later: counted under Completed only, its assignment history stays
        bearing = ClassificationMaster.objects.get(template_id=3001).noun
        ClassificationValue.objects.create(template_id=3001, noun=bearing, item_code_id='3001', isCompleted=True)
        cls = {c['template_id']: c for c in self.overview(self.mech_tl)['classes']}[3001]
        self.assertEqual((cls['total'], cls['assigned'], cls['remaining'], cls['completed']), (5, 2, 0, 3))
        self.assertEqual(sum(a['count'] for a in cls['allocations']), 3)
        self.assertEqual(self.MA.objects.count(), 3)

    def test_fully_assigned_gives_only_open_materials(self):
        self._complete_some()
        r = self.full(self.mech_tl, [3001], self.emp1)
        self.assertEqual((r.status_code, r.json()['assigned']), (200, 3), r.content)
        self.assertEqual(set(self.MA.objects.values_list('item_code_id', flat=True)), {'3001', '3002', '3003'})

    def test_class_items_lists_completed_and_incomplete(self):
        self._complete_some()
        self.split(self.mech_tl, 3001, [(self.emp1, 1)])                       # 3001 -> Emp1
        url = f'{API}class-assignment/items/'
        get = lambda user, st: self.api(user).get(url, {'team': self.mech.id, 'template_id': 3001, 'status': st})
        r = get(self.mech_tl, 'incomplete')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([(i['material_code'], i['completed'], i['assigned_to']) for i in r.json()['items']],
                         [('3001', False, 'Emp1'), ('3002', False, None), ('3003', False, None)])
        done = get(self.mech_tl, 'completed').json()['items']
        self.assertEqual([i['material_code'] for i in done], ['3004', '3005'])
        self.assertTrue(all(i['completed_date'] and i['completed_time'] for i in done))
        self.assertTrue(all(i['completed_date'] is None for i in r.json()['items']))
        self.assertEqual(get(self.pm, 'all').json()['count'], 5)               # PM / admin: read only, allowed
        self.assertEqual(get(self.mech_tl, 'bad').status_code, 400)
        self.assertEqual(self.api(self.elec_tl).get(url, {'team': self.mech.id, 'template_id': 3001}).status_code,
                         404)                                                   # another team's TL


class AssignedOnlyMembersTests(DisciplineFixture):
    """Members of an assigned-only team (Mechanical) see, open and submit only the materials assigned to them."""

    def setUp(self):
        super().setUp()
        Team.objects.filter(pk=self.mech.pk).update(assigned_only=True)
        self.mech.refresh_from_db()
        r = self.split(self.mech_tl, 3001, [(self.emp1, 2), (self.emp2, 2)])
        self.assertEqual(r.status_code, 200, r.content)
        self.mine = set(self.MA.objects.filter(user=self.emp1).values_list('item_code_id', flat=True))
        self.theirs = set(self.MA.objects.filter(user=self.emp2).values_list('item_code_id', flat=True))
        self.free = {'3001', '3002', '3003', '3004', '3005'} - self.mine - self.theirs

    def test_member_sees_only_their_assigned_materials(self):
        self.assertEqual(self.codes(self.emp1), self.mine)
        self.assertEqual(self.codes(self.emp2), self.theirs)
        self.assertEqual(services.restrict_materials(ItemSource.objects.all(), self.emp1).count(), 2)   # My Work
        names = {c['class_name'] for c in self.api(self.emp1).get('/api/class-dropdown/').json()}
        self.assertEqual(names, {'BEARING'})                    # GASKET 1001/1002: nothing assigned

    def test_member_cannot_open_or_submit_other_materials(self):
        other, free = sorted(self.theirs)[0], sorted(self.free)[0]
        for code in (other, free, '1001'):
            r = self.api(self.emp1).get('/api/im-dropdown/', {'item_code': code, 'template_id': 3001})
            self.assertEqual((r.status_code, r.json()['error']), (403, services.NOT_ASSIGNED), code)
        mine = sorted(self.mine)[0]
        self.assertEqual(self.api(self.emp1).get('/api/im-dropdown/', {'item_code': mine, 'template_id': 3001})
                         .status_code, 200)
        with self.assertRaises(services.WorkflowError):
            services.save_draft(self.emp1, self.payload(code=other, template_id=3001), submit=True)
        req = services.save_draft(self.emp1, self.payload(code=mine, template_id=3001), submit=True)
        self.assertEqual((req.status, req.team_id), (MCR.SUBMITTED, self.mech.id))     # to the Mechanical TL

    def test_tl_admin_pm_and_other_teams_unchanged(self):
        self.assertEqual(len(self.codes(self.mech_tl)), 7)       # TL: whole discipline
        self.assertEqual(len(self.codes(self.admin)), 8)
        self.assertEqual(len(self.codes(self.pm)), 8)
        self.assertIsNone(services.assigned_only_team(self.emp3))   # not a Mechanical member
        Team.objects.filter(pk=self.mech.pk).update(assigned_only=False)   # switched off: as before
        self.assertIsNone(services.assigned_only_team(self.emp1))


class UserHistoryTests(WorkflowTestCase):
    """User History: per user and day the logins, target, work done, working hours and activities."""
    URL = f'{API}user-history/'
    DAY = datetime(2026, 12, 1)

    def setUp(self):
        super().setUp()
        RolePermission.objects.update_or_create(role=self.role, page=Page.objects.get(route='my-work'),
                                                defaults={'can_view': True})

    def session(self, user, login, logout=None, seen=None):
        """Times as (hour, minute) of DAY."""
        at = lambda t: t and self.DAY + timedelta(hours=t[0], minutes=t[1])
        s = LoginHistory.objects.create(user=user, username=user.username, status='success', session_id=uuid.uuid4(),
                                        logout_at=at(logout), last_seen_at=at(seen))
        LoginHistory.objects.filter(pk=s.pk).update(login_at=at(login))

    def rows(self, viewer, **params):
        r = self.api(viewer).get(self.URL, params)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()['results']

    def set_targets(self, by, users, target, date=None):
        return self.api(by).post(f'{API}user-targets/', {'user_ids': [u.id for u in users], 'target': target,
                                                         **({'date': str(date)} if date else {})}, format='json')

    def day(self, viewer=None, user=None):
        return self.rows(viewer or self.admin, user=(user or self.emp1).id, **{'from': '2026-12-01', 'to': '2026-12-01'})

    def test_login_logout_and_working_hours(self):
        self.session(self.emp1, (9, 0), logout=(11, 0))
        self.session(self.emp1, (10, 0), logout=(12, 30))        # second browser at the same time: counted once
        self.session(self.emp1, (14, 0), seen=(15, 15))          # tab closed without Logout
        row, = self.day()
        self.assertEqual((row['login_time'], row['logout_time'], row['last_active'], row['session_open']),
                         ('2026-12-01T09:00:00', None, '2026-12-01T15:15:00', False))
        self.assertEqual(row['working_seconds'], (3 * 60 + 30 + 75) * 60)

    def test_logout_time_is_the_last_one(self):
        self.session(self.emp1, (9, 0), logout=(11, 0))
        self.session(self.emp1, (13, 0), logout=(17, 0))
        self.assertEqual(self.day()[0]['logout_time'], '2026-12-01T17:00:00')

    def test_session_over_midnight_is_split(self):
        self.session(self.emp1, (23, 0), logout=(25, 30))
        rows = self.rows(self.admin, user=self.emp1.id, **{'from': '2026-12-01', 'to': '2026-12-02'})
        self.assertEqual([(r['date'], r['working_seconds']) for r in rows],
                         [('2026-12-02', 5400), ('2026-12-01', 3600)])

    def test_old_login_without_last_use_ends_at_the_last_action(self):
        self.save(self.emp1)
        WorkflowEvent.objects.filter(actor=self.emp1).update(at=self.DAY + timedelta(hours=10))
        self.session(self.emp1, (9, 0))
        self.session(self.emp1, (11, 0))                         # nothing known after this login
        self.assertEqual(self.day()[0]['working_seconds'], 3600)

    def test_target_and_work(self):
        rid = self.submit(self.emp1)
        self.save(self.emp1, code='1002')                        # a draft is not completed work
        row, = self.rows(self.admin, user=self.emp1.id)
        self.assertEqual((row['target'], row['completed'], row['pending'], row['target_completed'], row['activities']),
                         (50, 1, 49, False, 3))
        today = UserDailyTarget.objects.get(user=self.emp1).date
        self.assertEqual(self.set_targets(self.admin, [self.emp1], 1).status_code, 200)
        row, = self.rows(self.admin, target='completed')
        self.assertEqual((row['user_id'], row['date'], row['pending'], row['target_completed']),
                         (self.emp1.id, str(today), 0, True))
        self.assertEqual(self.rows(self.admin, target='not_completed'), [])
        # Team Leader and Project Manager have no target: their decisions are the work done
        self.api(self.mech_tl).post(f'{API}requests/{rid}/approve/', {}, format='json')
        self.api(self.pm).post(f'{API}requests/{rid}/approve/', {}, format='json')
        for reviewer in (self.mech_tl, self.pm):                 # the TL's role has My Work here
            row, = self.rows(self.admin, user=reviewer.id)
            self.assertEqual((row['target'], row['target_completed'], row['completed'], row['pending']),
                             (None, None, 1, None))

    def test_who_sees_whom(self):
        for u in (self.admin, self.pm, self.mech_tl, self.emp1, self.emp3):
            self.session(u, (9, 0), logout=(10, 0))
        seen = lambda viewer: {r['username'] for r in self.rows(viewer, **{'from': '2026-12-01', 'to': '2026-12-01'})}
        self.assertEqual(seen(self.admin), {'admin', 'pm', 'mechtl', 'emp1', 'emp3'})
        self.assertEqual(seen(self.pm), {'pm', 'mechtl', 'emp1', 'emp3'})
        self.assertEqual(seen(self.mech_tl), {'mechtl', 'emp1'})
        self.assertEqual(self.day(self.mech_tl, self.emp3), [])
        self.assertEqual(self.api(self.emp1).get(self.URL).status_code, 403)
        self.assertEqual(self.api(self.mech_tl).get(f'{self.URL}{self.emp3.id}/').status_code, 404)

    def test_details(self):
        self.submit(self.emp1)
        self.save(self.emp1, code='1002')
        url = f'{self.URL}{self.emp1.id}/'
        d = self.api(self.admin).get(url).json()
        self.assertEqual([a['action'] for a in d['activities']], ['SAVED', 'SUBMITTED', 'SAVED'])
        self.assertEqual(d['summary']['completed'], 1)
        # drafts stay private, as in Workflow History
        d = self.api(self.mech_tl).get(url).json()
        self.assertEqual(([a['action'] for a in d['activities']], d['summary']['activities']), (['SUBMITTED'], 1))
        self.session(self.emp1, (9, 0), logout=(10, 0))
        d = self.api(self.admin).get(url, {'date': '2026-12-01'}).json()
        self.assertEqual([(a['action'], a['at']) for a in d['activities']],
                         [('LOGIN', '2026-12-01T09:00:00'), ('LOGOUT', '2026-12-01T10:00:00')])

    def test_bad_dates(self):
        for bad in ('nonsense', '2026-02-31'):
            self.assertEqual(self.api(self.admin).get(self.URL, {'from': bad}).status_code, 400)
            self.assertEqual(self.api(self.admin).get(f'{self.URL}{self.emp1.id}/', {'date': bad}).status_code, 400)

    # ---------- daily targets per user and day ----------

    def test_day_target_is_stored_and_past_days_never_change(self):
        self.session(self.emp1, (9, 0))                          # a login today stores today's target ...
        today = UserDailyTarget.objects.get(user=self.emp1).date
        UserDailyTarget.objects.filter(user=self.emp1).update(date=today - timedelta(days=1))   # ... now yesterday's
        self.assertEqual(self.set_targets(self.mech_tl, [self.emp1, self.emp2], 80).status_code, 200)
        target = lambda user, day: daily_targets.target_for(user, day)
        self.assertEqual([target(self.emp1, today + timedelta(days=n)) for n in (-1, 0, 1, 30)], [50, 80, 80, 80])
        # a later one takes over from its own day
        self.set_targets(self.admin, [self.emp1], 20, today + timedelta(days=7))
        self.assertEqual([target(self.emp1, today + timedelta(days=n)) for n in (6, 7, 8)], [80, 20, 20])
        self.assertEqual((target(self.emp2, today + timedelta(days=8)), target(self.emp4, today)), (80, 50))
        # a new default does not touch stored days
        with mock.patch('workflow.services.DAILY_PRODUCTION_TARGET', 60):
            self.assertEqual((target(self.emp1, today - timedelta(days=1)), target(self.emp4, today)), (50, 60))
        d = self.api(self.emp1).get(f'{API}my-work/daily-production/').json()      # same target in My Work
        self.assertEqual(d['target'], 80)

    def test_login_keeps_a_target_that_was_set(self):
        self.set_targets(self.admin, [self.emp1], 30)
        self.session(self.emp1, (9, 0))
        self.session(self.mech_tl, (9, 0))                       # reviewers have none
        t, = UserDailyTarget.objects.all()
        self.assertEqual((t.user, t.target, t.is_set, t.set_by), (self.emp1, 30, True, self.admin))

    def test_who_may_set_targets(self):
        names = lambda u: [x['name'] for x in self.api(u).get(f'{API}user-targets/').json()['users']]
        self.assertEqual(names(self.mech_tl), ['Emp1', 'Emp2'])
        self.assertEqual(names(self.admin), ['Emp1', 'Emp2', 'Emp3', 'Emp4'])
        self.assertEqual(self.set_targets(self.mech_tl, [self.emp1, self.emp3], 10).status_code, 403)    # other team
        for u in (self.emp1, self.pm):
            self.assertEqual(self.set_targets(u, [self.emp1], 10).status_code, 403)
        self.assertEqual(self.set_targets(self.admin, [self.pm], 10).status_code, 403)                   # no target
        self.assertFalse(UserDailyTarget.objects.exists())

    def test_invalid_targets_are_refused(self):
        for bad in (0, -5, 10000, 'x', 1.5, None, True):
            self.assertEqual(self.set_targets(self.admin, [self.emp1], bad).status_code, 400, bad)
        for bad in ('2026-02-31', 'x', '2020-01-01'):            # not a date / in the past
            self.assertEqual(self.set_targets(self.admin, [self.emp1], 10, bad).status_code, 400, bad)
        self.assertEqual(self.set_targets(self.admin, [], 10).status_code, 400)
