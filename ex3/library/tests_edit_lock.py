"""Editing lock per material code (library/edit_lock.py). Needs PostgreSQL."""
import threading
from datetime import timedelta
from unittest import mock

from django.db import ProgrammingError, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Page, Role, RolePermission, User
from library import edit_lock
from library.models import MaterialEditLock

URL = '/api/item-edit-lock/'


class EditLockTests(TestCase):
    def setUp(self):
        self.ann = User.objects.create_superuser('ann', password='x')
        self.bob = User.objects.create_superuser('bob', password='x')

    def client_of(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def edit(self, code, token, user=None, path=''):
        r = self.client_of(user or self.ann).post(URL + path, {'item_code': code, 'token': token}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def look(self, code, token, user=None):
        return self.client_of(user or self.ann).get(URL, {'item_code': code, 'token': token}).json()

    def test_second_copy_of_the_same_material_is_locked(self):
        self.assertFalse(self.edit('A', 'page1')['locked'])
        self.assertEqual(self.edit('A', 'page2'), {'locked': True, 'by_me': True, 'by': 'ann'})
        self.assertTrue(self.look('A', 'page2')['locked'])
        self.assertFalse(self.look('A', 'page1')['locked'])

    def test_other_materials_stay_editable(self):
        self.edit('A', 'page1')
        self.assertFalse(self.edit('B', 'page2')['locked'])

    def test_release_lets_the_other_copy_edit(self):
        self.edit('A', 'page1')
        self.edit('A', 'page1', path='release/')
        self.assertFalse(self.edit('A', 'page2')['locked'])

    def test_only_the_owner_can_release(self):
        self.edit('A', 'page1')
        self.edit('A', 'page2', path='release/')
        self.assertTrue(self.edit('A', 'page2')['locked'])

    def test_another_user(self):
        self.edit('A', 'page1')
        self.assertEqual(self.edit('A', 'x', self.bob), {'locked': True, 'by_me': False, 'by': 'ann'})

    def test_renewing_keeps_one_row(self):
        self.edit('A', 'page1')
        before = MaterialEditLock.objects.get().expires_at
        self.edit('A', 'page1')
        self.assertGreater(MaterialEditLock.objects.get().expires_at, before)

    def test_stale_lock_expires(self):
        self.edit('A', 'page1')
        MaterialEditLock.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertFalse(self.look('A', 'page2')['locked'])
        self.assertFalse(self.edit('A', 'page2')['locked'])
        self.assertTrue(self.edit('A', 'page1')['locked'])      # the old owner does not get it back

    def test_looking_does_not_lock(self):
        self.look('A', 'page1')
        self.assertFalse(MaterialEditLock.objects.exists())

    def test_bad_requests(self):
        c = self.client_of(self.ann)
        for data in ({}, {'item_code': 'A'}, {'item_code': 'A' * 19, 'token': 't'}, {'item_code': 'A', 'token': 't' * 65}):
            self.assertEqual(c.post(URL, data, format='json').status_code, 400)

    def test_permissions(self):
        self.assertEqual(APIClient().post(URL, {'item_code': 'A', 'token': 't'}, format='json').status_code, 401)
        page, _ = Page.objects.get_or_create(route='item-master-2', defaults={'name': 'x'})
        role = Role.objects.create(name='limited')
        perm = RolePermission.objects.create(role=role, page=page, can_view=True)
        c = self.client_of(User.objects.create_user('viewer', password='x', role=role))

        def post():
            u = User.objects.get(username='viewer')
            return self.client_of(u).post(URL, {'item_code': 'A', 'token': 't'}, format='json').status_code
        self.assertEqual(c.get(URL, {'item_code': 'A', 'token': 't'}).status_code, 200)
        self.assertEqual(post(), 403)
        for field in ('can_edit', 'can_create'):
            RolePermission.objects.filter(pk=perm.pk).update(**{'can_edit': False, 'can_create': False, field: True})
            self.assertEqual(post(), 200, field)

    def save(self, code, user=None, **extra):
        # id of a record that does not exist: 404 = the lock let the save through, nothing is written
        return self.client_of(user or self.ann).put(
            '/api/im-dropdown/', {'enriched_data': {'id': 999999999, 'item_code': code}, **extra}, format='json')

    def test_save_is_refused_while_another_copy_edits(self):
        self.edit('A', 'page1')
        r = self.save('A', edit_token='page2')
        self.assertEqual(r.status_code, 409)
        self.assertIn('by you', r.json()['error'])
        self.assertIn('by ann', self.save('A', self.bob, edit_token='x').json()['error'])
        self.assertEqual(self.save('A', edit_token='page1').status_code, 404)
        self.assertEqual(self.save('B', edit_token='page2').status_code, 404)

    def test_save_without_a_token_is_unchanged(self):
        self.edit('A', 'page1')
        self.assertEqual(self.save('A').status_code, 404)       # Material Enrichment page

    def test_before_the_migration_everything_works_unlocked(self):
        error = ProgrammingError('no table')
        error.__cause__ = type('E', (Exception,), {'sqlstate': '42P01'})()
        with mock.patch.object(edit_lock.MaterialEditLock, 'objects') as objects:
            objects.select_for_update.side_effect = objects.filter.side_effect = error
            objects.select_related.side_effect = error
            self.assertFalse(self.edit('A', 'page1')['locked'])
            self.assertFalse(self.look('A', 'page1')['locked'])
            self.edit('A', 'page1', path='release/')
            self.assertEqual(self.save('A', edit_token='page1').status_code, 404)


class EditLockRaceTests(TransactionTestCase):
    def test_only_one_of_many_simultaneous_starts_wins(self):
        user = User.objects.create_superuser('ann', password='x')
        got = []

        def work(n):
            try:
                got.append(edit_lock.acquire('A', f'page{n}', user) is None)
            finally:
                connections.close_all()
        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual((got.count(True), len(got)), (1, 8))
