from django.test import TestCase
from rest_framework.test import APIClient

from core.models import LoginHistory, Page, Role, RolePermission, User
from core.role_matrix import ROLE_MATRIX, PAGES, seed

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
        self.assertEqual(len(admin_menu), Page.objects.count())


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
