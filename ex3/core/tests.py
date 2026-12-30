from django.test import TestCase
from rest_framework.test import APIClient

from core.models import LoginHistory, Page, Role, RolePermission, User
from core.role_matrix import ROLE_MATRIX, PAGES, USER_DASHBOARD_ROUTES, seed

PASSWORD = 'Str0ng!Passw0rd#'


class RoleTestBase(TestCase):
    """Migration 0003 already seeds roles/pages into the test DB; seed() again is a no-op."""

    @classmethod
    def setUpTestData(cls):
        seed(Role, Page, RolePermission)
        cls.users = {}
        for name, key in [('Admin', 'admin'), ('Project Manager', 'pm'),
                          ('Team Leader', 'tl'), ('Catalogue Engineer', 'ce')]:
            cls.users[key] = User.objects.create_user(
                username=key, password=PASSWORD, role=Role.objects.get(name=name))
        cls.users['norole'] = User.objects.create_user(username='norole', password=PASSWORD)

    def client_for(self, key):
        client = APIClient()
        client.force_authenticate(self.users[key])
        return client


class SeedTests(RoleTestBase):
    def test_roles_and_pages_seeded(self):
        self.assertEqual(Page.objects.count(), len(PAGES))
        for name in ROLE_MATRIX:
            self.assertTrue(Role.objects.filter(name=name).exists(), name)
        self.assertTrue(Role.objects.get(name='Admin').is_admin)
        # every role has a row for every page
        for role in Role.objects.filter(name__in=ROLE_MATRIX):
            self.assertEqual(RolePermission.objects.filter(role=role).count(), len(PAGES))

    def test_seed_keeps_edits_unless_reset(self):
        role = Role.objects.get(name='Catalogue Engineer')
        perm = RolePermission.objects.get(role=role, page__route='uoms')
        perm.can_delete = True
        perm.save()
        seed(Role, Page, RolePermission)
        perm.refresh_from_db()
        self.assertTrue(perm.can_delete)
        seed(Role, Page, RolePermission, reset=True)
        perm.refresh_from_db()
        self.assertFalse(perm.can_delete)


class ScreenPermissionTests(RoleTestBase):
    def assertStatus(self, key, method, url, expected, data=None):
        resp = getattr(self.client_for(key), method)(url, data or {}, format='json')
        if isinstance(expected, int):
            expected = [expected]
        self.assertIn(resp.status_code, expected,
                      f'{key} {method.upper()} {url} -> {resp.status_code}')
        return resp

    def test_view_list(self):
        for key in ['admin', 'pm', 'tl', 'ce']:
            self.assertStatus(key, 'get', '/api/uoms/', 200)
        self.assertStatus('norole', 'get', '/api/uoms/', 403)

    def test_create_reference_master(self):
        # Team Leader may create UOMs, PM and CE may not (validation errors = allowed through)
        self.assertStatus('tl', 'post', '/api/uoms/', [201, 400])
        self.assertStatus('admin', 'post', '/api/uoms/', [201, 400])
        self.assertStatus('pm', 'post', '/api/uoms/', 403)
        self.assertStatus('ce', 'post', '/api/uoms/', 403)

    def test_delete_rules(self):
        # Delete of a missing record: 404 means permission passed, 403 means blocked
        self.assertStatus('tl', 'delete', '/api/uoms/999999/', 403)
        self.assertStatus('tl', 'delete', '/api/item-master/999999/', 404)
        self.assertStatus('ce', 'delete', '/api/item-master/999999/', 403)
        self.assertStatus('pm', 'delete', '/api/project-configuration/999999/', 404)

    def test_catalogue_engineer_can_create_items(self):
        self.assertStatus('ce', 'post', '/api/item-master/', [201, 400])
        self.assertStatus('pm', 'post', '/api/item-master/', 403)

    def test_setup_screens(self):
        self.assertStatus('pm', 'post', '/api/project-configuration/', [201, 400])
        self.assertStatus('tl', 'post', '/api/project-configuration/', 403)

    def test_upload_and_download_use_model_screen(self):
        # Upload without file -> 400 when allowed, 403 when blocked
        self.assertStatus('tl', 'post', '/api/uploadtemplate/', 400, {'model': 'uom'})
        self.assertStatus('ce', 'post', '/api/uploadtemplate/', 403, {'model': 'uom'})
        self.assertStatus('ce', 'post', '/api/uploadtemplate/', 400, {'model': 'item_source'})
        self.assertStatus('ce', 'post', '/api/uploadtemplate/', 403, {'model': 'unknown'})
        # Full-data download needs export; CE has no export on reference masters
        self.assertStatus('ce', 'post', '/api/downloadtemplate/', 403, {'model': 'uom', 'type': 'data'})
        self.assertStatus('ce', 'post', '/api/start-download/', 403, {'model': 'uom', 'type': 'data'})

    def test_dropdowns_and_search(self):
        self.assertStatus('ce', 'get', '/api/cm-dropdown/', [200, 400])
        self.assertStatus('norole', 'get', '/api/cm-dropdown/', 403)
        self.assertStatus('norole', 'post', '/api/search/', 403, {'table': 'x'})
        self.assertStatus('ce', 'post', '/api/search/', 400, {'table': 'x'})

    def test_admin_only_cleanup(self):
        self.assertStatus('pm', 'delete', '/api/celearup-temp-uploads/', 403)

    def test_user_menu(self):
        menu = self.client_for('ce').get('/api/user-menu/').json()
        routes = {m['url'] for m in menu}
        self.assertIn('item-master', routes)
        self.assertNotIn('user-management', routes)
        item = next(m for m in menu if m['url'] == 'item-master')
        self.assertEqual(item['permissions'],
                         {'view': True, 'create': True, 'edit': True, 'delete': False, 'export': False})
        admin_menu = self.client_for('admin').get('/api/user-menu/').json()
        # every screen except the "user" role's dashboard (My Work)
        self.assertEqual({m['url'] for m in admin_menu},
                         {route for route, _ in PAGES} - set(USER_DASHBOARD_ROUTES))
        self.assertFalse(routes & set(USER_DASHBOARD_ROUTES))

    def test_material_enrichment_names(self):
        menu = {m['url']: m['name'] for m in self.client_for('ce').get('/api/user-menu/').json()}
        self.assertEqual(menu['item-master'], 'Material Enrichment Old')
        self.assertEqual(menu['item-master-2'], 'Material Enrichment')

    def test_my_work_is_granted_to_the_user_role_only(self):
        from importlib import import_module
        from django.apps import apps
        role = Role.objects.create(name='user')
        # screens the role had switched off before the migration
        for route in ('item-master-2', 'report'):
            RolePermission.objects.create(role=role, page=Page.objects.get(route=route))
        import_module('core.migrations.0027_seed_my_work_pages').forwards(apps, None)
        user = User.objects.create_user(username='u1', password=PASSWORD, role=role)
        client = APIClient()
        client.force_authenticate(user)
        menu = {m['url']: m['permissions'] for m in client.get('/api/user-menu/').json()}
        self.assertEqual(set(menu), {*USER_DASHBOARD_ROUTES, 'my-requests', 'item-master-2'})
        self.assertTrue(menu['item-master-2']['create'] and menu['item-master-2']['edit'])
        self.assertFalse(menu['item-master-2']['delete'])
        self.assertFalse(RolePermission.objects.filter(page__route='my-work', can_view=True)
                         .exclude(role=role).exists())


class AdminApiTests(RoleTestBase):
    def test_only_admin_reaches_user_management(self):
        self.assertEqual(self.client_for('pm').get('/api/users/').status_code, 403)
        self.assertEqual(self.client_for('admin').get('/api/users/').status_code, 200)

    def test_create_user_and_bulk_assign(self):
        admin = self.client_for('admin')
        resp = admin.post('/api/users/', {'username': 'eng1', 'password': PASSWORD,
                                          'role': Role.objects.get(name='Team Leader').id}, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertNotIn('password', resp.json())
        new_id = resp.json()['id']
        self.assertTrue(User.objects.get(pk=new_id).check_password(PASSWORD))

        ce = Role.objects.get(name='Catalogue Engineer')
        resp = admin.post(f'/api/roles/{ce.id}/assign-users/',
                          {'user_ids': [new_id, self.users['tl'].id]}, format='json')
        self.assertEqual(resp.json()['updated'], 2)
        members = admin.get(f'/api/roles/{ce.id}/users/').json()
        self.assertEqual({m['username'] for m in members}, {'eng1', 'tl', 'ce'})

    def test_weak_password_rejected(self):
        resp = self.client_for('admin').post('/api/users/', {'username': 'x', 'password': '123'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_permission_grid_round_trip(self):
        admin = self.client_for('admin')
        pm = Role.objects.get(name='Project Manager')
        rows = admin.get(f'/api/roles/{pm.id}/permissions/').json()
        self.assertEqual(len(rows), Page.objects.count())
        for row in rows:
            if row['page_route'] == 'uoms':
                row['can_create'] = True
        resp = admin.put(f'/api/roles/{pm.id}/permissions/', rows, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(RolePermission.objects.get(role=pm, page__route='uoms').can_create)
        # takes effect immediately
        self.assertIn(self.client_for('pm').post('/api/uoms/', {}, format='json').status_code, [201, 400])

    def test_role_with_users_cannot_be_deleted(self):
        tl = Role.objects.get(name='Team Leader')
        self.assertEqual(self.client_for('admin').delete(f'/api/roles/{tl.id}/').status_code, 400)
        empty = Role.objects.create(name='Temp')
        self.assertEqual(self.client_for('admin').delete(f'/api/roles/{empty.id}/').status_code, 204)

    def test_admin_cannot_lock_themselves_out(self):
        admin = self.client_for('admin')
        me = self.users['admin']
        self.assertEqual(admin.patch(f'/api/users/{me.id}/', {'is_active': False}, format='json').status_code, 400)
        self.assertEqual(admin.delete(f'/api/users/{me.id}/').status_code, 400)
        tl = Role.objects.get(name='Team Leader')
        self.assertEqual(admin.patch(f'/api/users/{me.id}/', {'role': tl.id}, format='json').status_code, 400)

    def test_delete_deactivates(self):
        target = self.users['ce']
        self.assertEqual(self.client_for('admin').delete(f'/api/users/{target.id}/').status_code, 204)
        target.refresh_from_db()
        self.assertFalse(target.is_active)


class LoginHistoryTests(RoleTestBase):
    """Login/logout tracking through the real JWT endpoints (no force_authenticate)."""

    def login(self, username, password=PASSWORD, **extra):
        return APIClient().post('/api/token/', {'username': username, 'password': password},
                                format='json', **extra)

    @staticmethod
    def bearer(access):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        return client

    def test_successful_login_is_recorded(self):
        from rest_framework_simplejwt.tokens import AccessToken
        resp = self.login('ce', HTTP_X_FORWARDED_FOR='10.1.2.3, 172.16.0.1',
                          HTTP_USER_AGENT='TestBrowser/1.0')
        self.assertEqual(resp.status_code, 200)
        entry = LoginHistory.objects.get(username='ce')
        self.assertEqual(entry.status, LoginHistory.STATUS_SUCCESS)
        self.assertEqual(entry.user, self.users['ce'])
        self.assertEqual(entry.ip_address, '10.1.2.3')
        self.assertEqual(entry.user_agent, 'TestBrowser/1.0')
        self.assertIsNone(entry.logout_at)
        self.assertEqual(AccessToken(resp.json()['access'])['sid'], str(entry.session_id))
        self.users['ce'].refresh_from_db()
        self.assertIsNotNone(self.users['ce'].last_login)

    def test_failed_logins_are_recorded(self):
        self.assertEqual(self.login('ce', 'wrong-password').status_code, 401)
        self.assertEqual(self.login('ghost', 'whatever').status_code, 401)
        known = LoginHistory.objects.get(username='ce')
        self.assertEqual(known.status, LoginHistory.STATUS_FAILED)
        self.assertEqual(known.user, self.users['ce'])
        self.assertIsNone(known.session_id)
        unknown = LoginHistory.objects.get(username='ghost')
        self.assertEqual(unknown.status, LoginHistory.STATUS_FAILED)
        self.assertIsNone(unknown.user)

    def test_logout_closes_session_and_revokes_tokens(self):
        tokens = self.login('ce').json()
        client = self.bearer(tokens['access'])
        self.assertEqual(client.get('/api/me/').status_code, 200)
        # refresh keeps the same session id
        refreshed = APIClient().post('/api/token/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(refreshed.status_code, 200)

        resp = APIClient().post('/api/logout/', {'refresh': refreshed.json()['refresh']}, format='json')
        self.assertEqual(resp.status_code, 204)
        entry = LoginHistory.objects.get(username='ce')
        self.assertIsNotNone(entry.logout_at)
        self.assertEqual(entry.logout_reason, LoginHistory.REASON_MANUAL)

        self.assertEqual(client.get('/api/me/').status_code, 401)
        self.assertEqual(self.bearer(refreshed.json()['access']).get('/api/me/').status_code, 401)
        again = APIClient().post('/api/token/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(again.status_code, 401)

    def test_logout_reason_expired(self):
        tokens = self.login('ce').json()
        APIClient().post('/api/logout/', {'refresh': tokens['refresh'], 'reason': 'expired'}, format='json')
        self.assertEqual(LoginHistory.objects.get(username='ce').logout_reason, LoginHistory.REASON_EXPIRED)

    def test_logout_with_bad_token_still_succeeds(self):
        self.assertEqual(APIClient().post('/api/logout/', {}, format='json').status_code, 204)
        self.assertEqual(APIClient().post('/api/logout/', {'refresh': 'garbage'}, format='json').status_code, 204)

    def test_history_screen_is_admin_only(self):
        self.login('ce')
        self.login('ce', 'nope')
        self.assertEqual(self.client_for('ce').get('/api/login-history/').status_code, 403)
        resp = self.client_for('admin').get('/api/login-history/')
        self.assertEqual(resp.status_code, 200)
        rows = resp.json()
        self.assertEqual({r['status'] for r in rows}, {'success', 'failed'})
        success = next(r for r in rows if r['status'] == 'success')
        self.assertEqual(success['session_state'], 'active')
        self.assertEqual(success['role_name'], 'Catalogue Engineer')
        failed = self.client_for('admin').get('/api/login-history/?status=failed').json()
        self.assertEqual([r['status'] for r in failed], ['failed'])


class RenameMasterMenusMigrationTests(TestCase):
    """0026: old Master screens -> '<name> (Old)', Master 1 screens lose the ' 1' (existing database)."""

    def test_existing_names_are_renamed_and_reversible(self):
        import importlib
        from django.apps import apps as django_apps
        from core.models import Page
        migration = importlib.import_module('core.migrations.0026_rename_master_menus')
        # names as they were before 0026
        Page.objects.filter(route='uom-master-1').update(name='UOM Master 1')
        Page.objects.filter(route='discipline-1').update(name='Discipline 1')
        Page.objects.filter(route='uoms').update(name='UOM Master')
        Page.objects.filter(route='discipline').update(name='Discipline')
        migration.forwards(django_apps, None)
        names = dict(Page.objects.filter(route__in=['uoms', 'uom-master-1', 'discipline', 'discipline-1', 'item-source-1'])
                     .values_list('route', 'name'))
        self.assertEqual(names, {'uoms': 'UOM Master (Old)', 'uom-master-1': 'UOM Master', 'discipline': 'Discipline (Old)',
                                 'discipline-1': 'Discipline', 'item-source-1': 'Client Source Data'})
        migration.forwards(django_apps, None)   # runs twice safely
        self.assertEqual(Page.objects.get(route='uoms').name, 'UOM Master (Old)')
        migration.backwards(django_apps, None)
        self.assertEqual(Page.objects.get(route='uoms').name, 'UOM Master')
        self.assertEqual(Page.objects.get(route='uom-master-1').name, 'UOM Master 1')


class MyAccountTests(RoleTestBase):
    """My Profile, Account Settings and own Login History: every role, own account only."""
    URL = '/api/my-account/'

    def setUp(self):
        role = Role.objects.create(name='user')
        RolePermission.objects.create(role=role, page=Page.objects.get(route='my-work'), can_view=True)
        self.user = User.objects.create_user('u1', email='u1@x.example', password=PASSWORD, role=role)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def patch(self, **data):
        return self.client.patch(self.URL, data, format='json')

    def test_edit_details(self):
        from library.models import DisciplineMaster
        mech = DisciplineMaster.objects.create(discipline='MECH')
        r = self.patch(first_name='Asha', last_name='K', discipline=mech.id)
        self.assertEqual(r.status_code, 200, r.content)
        data = self.client.get(self.URL).json()
        self.assertEqual((data['first_name'], data['discipline_name'], data['role_name']), ('Asha', 'MECH', 'user'))
        self.assertEqual(data['discipline_options'], [{'id': mech.id, 'discipline': 'MECH'}])
        self.assertNotIn('new_password', data)
        self.assertEqual(self.patch(first_name=' ').status_code, 400)

    def test_role_username_and_rights_cannot_be_changed(self):
        admin = Role.objects.get(name='Admin')
        self.patch(first_name='A', role=admin.id, role_name='Admin', username='admin2', is_superuser=True, is_staff=True)
        self.user.refresh_from_db()
        self.assertEqual((self.user.role.name, self.user.username, self.user.is_superuser, self.user.is_staff),
                         ('user', 'u1', False, False))

    def test_email_needs_the_current_password_and_must_be_free(self):
        self.assertIn('current_password', self.patch(email='new@x.example').json())
        self.assertIn('current_password', self.patch(email='new@x.example', current_password='wrong').json())
        self.assertEqual(self.patch(email='new@x.example', current_password=PASSWORD).status_code, 200)
        User.objects.create_user('other@x.example', email='taken@x.example', password=PASSWORD)
        for email in ('TAKEN@x.example', 'other@x.example'):
            self.assertIn('email', self.patch(email=email, current_password=PASSWORD).json(), email)
        self.assertEqual(self.patch(email='new@x.example', first_name='B').status_code, 200)     # not changed

    def test_change_password(self):
        new = 'Another-Strong-77'
        self.assertIn('current_password', self.patch(new_password=new).json())
        self.assertIn('new_password', self.patch(new_password='123', current_password=PASSWORD).json())
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))
        self.assertEqual(self.patch(new_password=new, current_password=PASSWORD).status_code, 200)
        login = lambda p: APIClient().post('/api/token/', {'username': 'u1', 'password': p}, format='json').status_code
        self.assertEqual((login(new), login(PASSWORD)), (200, 401))

    def test_employee_information_is_read_only_contact_details_are_not(self):
        from workflow.models import Team, TeamMembership
        User.objects.filter(pk=self.user.pk).update(employee_id='E-7', department='Stores', join_date='2024-03-01')
        leader = User.objects.create_user('lead', first_name='Lee', last_name='Der', password=PASSWORD)
        self.user.refresh_from_db()
        self.assertIsNone(self.client.get(self.URL).json()['reporting_manager'])
        team = Team.objects.create(code='T9', name='T9', leader=leader)
        TeamMembership.objects.create(user=self.user, team=team)
        r = self.patch(employee_id='E-1', department='X', designation='Boss', office='X', join_date='2020-01-01',
                       is_active=False, phone='+971 50 123 4567', personal_email='me@home.example')
        self.assertEqual(r.status_code, 200, r.content)
        self.client.force_authenticate(User.objects.get(pk=self.user.pk))
        data = self.client.get(self.URL).json()
        self.assertEqual([data[k] for k in ('employee_id', 'department', 'designation', 'office', 'join_date',
                                            'is_active', 'phone', 'personal_email', 'reporting_manager')],
                         ['E-7', 'Stores', '', '', '2024-03-01', True, '+971 50 123 4567', 'me@home.example', 'Lee Der'])
        self.assertEqual(self.client.get('/api/me/').json()['employee_id'], 'E-7')
        self.assertIn('phone', self.patch(phone='call me').json())
        self.assertIn('personal_email', self.patch(personal_email='nope').json())

    def test_login_history_is_own_logins_latest_first(self):
        for _ in range(2):
            tokens = APIClient().post('/api/token/', {'username': 'u1', 'password': PASSWORD}, format='json').json()
        APIClient().post('/api/token/', {'username': 'u1', 'password': 'bad'}, format='json')
        APIClient().post('/api/token/', {'username': 'admin', 'password': PASSWORD}, format='json')
        APIClient().post('/api/logout/', {'refresh': tokens['refresh'], 'reason': 'manual'}, format='json')
        data = self.client.get('/api/my-login-history/').json()
        self.assertEqual(data['count'], 2)
        self.assertEqual([r['session_state'] for r in data['results']], ['logged_out', 'active'])
        self.assertEqual({r['username'] for r in data['results']}, {'u1'})

    def test_every_role_has_its_own_account_only(self):
        for name in ('ce', 'admin', 'norole'):
            client = self.client_for(name)
            self.assertEqual(client.get(self.URL).json()['username'], name)
            self.assertEqual(client.patch(self.URL, {'first_name': 'N-' + name}, format='json').status_code, 200)
            self.assertEqual(client.get('/api/my-login-history/').status_code, 200)
            self.assertEqual(User.objects.get(username=name).first_name, 'N-' + name)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, '')
        for url in (self.URL, '/api/my-login-history/'):
            self.assertEqual(APIClient().get(url).status_code, 401)


class ProjectCodeTests(RoleTestBase):
    """Second step of the login. Project 1100 comes from library migration 0015."""
    URL = '/api/project-code/'

    def test_every_user_can_open_project_1100(self):
        for key in self.users:
            resp = self.client_for(key).post(self.URL, {'project_code': ' 1100 '}, format='json')
            self.assertEqual(resp.status_code, 200, key)
            self.assertEqual(resp.json(), {'project_code': '1100', 'client_name': 'Abu Dhabi National Oil Company'})

    def test_wrong_or_missing_code_is_refused(self):
        for code in ('9999', '110', '', None):
            resp = self.client_for('ce').post(self.URL, {'project_code': code}, format='json')
            self.assertEqual(resp.status_code, 400, code)
            self.assertIn('detail', resp.json())

    def test_login_is_required(self):
        self.assertEqual(APIClient().post(self.URL, {'project_code': '1100'}, format='json').status_code, 401)


class LastSeenTests(RoleTestBase):
    """LoginHistory.last_seen_at: when the session was last used (working hours in User History)."""

    def setUp(self):
        tokens = APIClient().post('/api/token/', {'username': 'ce', 'password': PASSWORD}, format='json').json()
        self.refresh = tokens['refresh']
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    def seen(self):
        return LoginHistory.objects.get(username='ce').last_seen_at

    def test_requests_of_the_user_are_recorded(self):
        self.assertEqual(self.client.get('/api/me/').status_code, 200)
        first = self.seen()
        self.assertIsNotNone(first)
        self.client.get('/api/me/')
        self.assertEqual(self.seen(), first)        # not written again within the minute

    def test_background_checks_are_not(self):
        for url in ('/api/workflow/notifications/', '/api/workflow/tl/summary/'):
            self.client.get(url)
        self.client.post('/api/item-edit-lock/', {}, format='json')
        self.assertIsNone(self.seen())
