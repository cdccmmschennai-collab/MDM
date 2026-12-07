"""Tests for ItemMasterAttachmentAPIView (Item Master 2 Attachment tab). No database: the ORM is mocked."""
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from library.views import ATTACHMENT_MAX_BYTES, ItemMasterAttachmentAPIView

URL = '/api/item-master-attachments/'


def admin():
    return SimpleNamespace(id=1, is_authenticated=True, is_superuser=True, role=None, role_id=None)


class AttachmentUploadValidationTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = ItemMasterAttachmentAPIView.as_view()
        im = mock.patch('library.views.ItemMaster.objects')
        self.item_master = im.start()
        self.addCleanup(im.stop)
        self.item_master.filter.return_value.first.return_value = SimpleNamespace(pk=7, item_code_id='M100')
        src = mock.patch('library.views.ItemSource.objects')
        self.item_source = src.start()
        self.addCleanup(src.stop)
        self.item_source.filter.return_value.exists.return_value = True
        att = mock.patch('library.views.ItemMasterAttachments.objects')
        self.attachments = att.start()
        self.addCleanup(att.stop)
        self.attachments.filter.return_value.count.return_value = 0

    def post(self, data):
        request = self.factory.post(URL, data, format='multipart')
        force_authenticate(request, user=admin())
        return self.view(request)

    def upload(self, name='spec.pdf', content=b'%PDF-1.4 test', **extra):
        data = {'item_code': 'M100', 'file': SimpleUploadedFile(name, content)}
        data.update(extra)
        return self.post(data)

    def test_rejects_without_material(self):
        r = self.upload(item_code='')
        self.assertEqual(r.status_code, 400)
        self.assertIn('Select a material first', r.data['error'])

    def test_rejects_unknown_material(self):
        self.item_source.filter.return_value.exists.return_value = False
        self.assertEqual(self.upload().status_code, 400)

    def test_rejects_unknown_item(self):
        self.item_master.filter.return_value.first.return_value = None
        self.assertEqual(self.upload(item_master='7').status_code, 400)

    def test_rejects_item_of_another_material(self):
        r = self.upload(item_master='7', item_code='OTHER')
        self.assertEqual(r.status_code, 400)

    def _created(self):
        self.attachments.create.return_value = SimpleNamespace(id=3)
        ser = mock.patch('library.views.ItemMasterAttachmentSerializer')
        ser.start().return_value.data = {'id': 3}
        self.addCleanup(ser.stop)

    def test_accepts_unsaved_item(self):
        """No enriched item yet: the file is linked to the Material Code only."""
        self._created()
        self.assertEqual(self.upload().status_code, 201)
        kwargs = self.attachments.create.call_args.kwargs
        self.assertEqual(kwargs['item_code_id'], 'M100')
        self.assertIsNone(kwargs['ItemMaster'])

    def test_links_saved_item_too(self):
        self._created()
        self.assertEqual(self.upload(item_master='7').status_code, 201)
        kwargs = self.attachments.create.call_args.kwargs
        self.assertEqual(kwargs['item_code_id'], 'M100')
        self.assertEqual(kwargs['ItemMaster'].pk, 7)

    def test_rejects_disallowed_types(self):
        for name in ['run.exe', 'page.html', 'script.js', 'noextension']:
            r = self.upload(name=name)
            self.assertEqual(r.status_code, 400, name)
            self.assertIn('File type not allowed', r.data['error'])

    def test_rejects_empty_file(self):
        r = self.upload(content=b'')
        self.assertEqual(r.status_code, 400)

    def test_rejects_too_large(self):
        with mock.patch('library.views.ATTACHMENT_MAX_BYTES', 10):
            r = self.upload(content=b'x' * 11)
        self.assertEqual(r.status_code, 400)
        self.assertIn('25 MB', r.data['error'])
        self.assertEqual(ATTACHMENT_MAX_BYTES, 25 * 1024 * 1024)

    def test_rejects_when_item_full(self):
        self.attachments.filter.return_value.count.return_value = 50
        self.assertEqual(self.upload().status_code, 400)

    def test_accepts_allowed_types_and_strips_path(self):
        created = SimpleNamespace(id=3, ItemMaster_id=7, file_name='a.pdf', file_type='pdf',
                                  file_size=13, created_date=None, created_by=None)
        self.attachments.create.return_value = created
        with mock.patch('library.views.ItemMasterAttachmentSerializer') as ser:
            ser.return_value.data = {'id': 3}
            for name in ['Spec.PDF', 'list.xlsx', 'data.csv', 'photo.jpeg', 'note.docx', '..\\..\\evil.png']:
                r = self.upload(name=name)
                self.assertEqual(r.status_code, 201, name)
        kwargs = self.attachments.create.call_args.kwargs
        self.assertEqual(kwargs['file_name'], 'evil.png')
        self.assertEqual(kwargs['file_type'], 'png')
        self.assertEqual(kwargs['created_by'], 1)


class AttachmentRoutingTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = ItemMasterAttachmentAPIView.as_view()

    def call(self, method, url, **kwargs):
        request = getattr(self.factory, method)(url)
        force_authenticate(request, user=admin())
        return self.view(request, **kwargs)

    def test_list_requires_item_code(self):
        self.assertEqual(self.call('get', URL).status_code, 400)

    def test_detail_get_is_not_a_download(self):
        self.assertEqual(self.call('get', URL + '5/', pk=5).status_code, 405)

    def test_delete_needs_pk(self):
        self.assertEqual(self.call('delete', URL).status_code, 405)


class AttachmentPermissionVerbTests(SimpleTestCase):
    def test_read_is_view_write_is_edit(self):
        view = ItemMasterAttachmentAPIView()
        for method, verb in [('GET', 'view'), ('POST', 'edit'), ('DELETE', 'edit')]:
            self.assertEqual(view.get_required_action(SimpleNamespace(method=method)), verb, method)
        self.assertIn('item-master-2', view.page_route)
