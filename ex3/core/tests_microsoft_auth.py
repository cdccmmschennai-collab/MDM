"""Sign in with Microsoft (core/microsoft_auth.py). Tokens are signed with a test key: no network."""
import time
from unittest import mock

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core import microsoft_auth
from core.models import LoginHistory, User

CLIENT = '11111111-2222-3333-4444-555555555555'
TENANT = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def ms_token(key=KEY, **overrides):
    now = int(time.time())
    claims = {'aud': CLIENT, 'tid': TENANT, 'iss': f'https://login.microsoftonline.com/{TENANT}/v2.0',
              'iat': now, 'nbf': now, 'exp': now + 3600, 'preferred_username': 'Jane.Doe@adnoc.example'}
    claims.update(overrides)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm='RS256')


@override_settings(MS_CLIENT_ID=CLIENT, MS_TENANT_ID=TENANT)
class MicrosoftLoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('jdoe', email='jane.doe@adnoc.example', password='x-Pass-123')
        patcher = mock.patch.object(microsoft_auth, '_signing_key', return_value=KEY.public_key())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.api = APIClient()

    def post(self, token):
        return self.api.post('/api/auth/microsoft/', {'id_token': token}, format='json')

    def test_valid_token_signs_in_matching_user_with_login_history(self):
        res = self.post(ms_token())
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn('access', res.data)
        entry = LoginHistory.objects.get(user=self.user)
        self.assertEqual(entry.status, LoginHistory.STATUS_SUCCESS)
        self.assertIsNotNone(entry.session_id)
        # the issued token works on the API like a password login
        self.api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.assertEqual(self.api.get('/api/me/').status_code, 200)

    def test_username_match_when_no_email(self):
        User.objects.create_user('ali@adnoc.example', password='x-Pass-123')
        self.assertEqual(self.post(ms_token(preferred_username='ALI@adnoc.example')).status_code, 200)

    def test_rejected_tokens(self):
        cases = {
            'wrong app': ms_token(aud='someone-else'),
            'expired': ms_token(exp=int(time.time()) - 3600, iat=int(time.time()) - 7200),
            'other tenant': ms_token(tid='ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee',
                                     iss='https://login.microsoftonline.com/ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee/v2.0'),
            'forged issuer': ms_token(iss='https://evil.example/v2.0'),
            'garbage': 'not-a-token',
        }
        for name, token in cases.items():
            self.assertEqual(self.post(token).status_code, 401, name)
        self.assertFalse(LoginHistory.objects.filter(status=LoginHistory.STATUS_SUCCESS).exists())

    def test_wrong_signature_rejected(self):
        self.assertEqual(self.post(ms_token(key=OTHER_KEY)).status_code, 401)

    def test_unknown_or_disabled_user_is_403_and_recorded(self):
        res = self.post(ms_token(preferred_username='nobody@adnoc.example'))
        self.assertEqual(res.status_code, 403)
        self.assertIn('ask an admin', res.data['detail'])
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.post(ms_token()).status_code, 403)
        self.assertEqual(LoginHistory.objects.filter(status=LoginHistory.STATUS_FAILED).count(), 2)

    def test_config_endpoint(self):
        res = self.api.get('/api/auth/microsoft/')
        self.assertEqual(res.data, {'enabled': True, 'client_id': CLIENT,
                                    'authority': f'https://login.microsoftonline.com/{TENANT}'})

    @override_settings(MS_CLIENT_ID='')
    def test_off_when_not_configured(self):
        self.assertFalse(self.api.get('/api/auth/microsoft/').data['enabled'])
        self.assertEqual(self.post(ms_token()).status_code, 404)

    @override_settings(MS_TENANT_ID='organizations')
    def test_any_work_tenant_but_not_personal_accounts(self):
        self.assertEqual(self.post(ms_token()).status_code, 200)
        personal = microsoft_auth.CONSUMER_TENANT
        self.assertEqual(self.post(ms_token(tid=personal,
                                            iss=f'https://login.microsoftonline.com/{personal}/v2.0')).status_code, 401)


class PasswordLoginUnchangedTests(TestCase):
    def test_password_login_still_issues_tokens_and_history(self):
        User.objects.create_user('pwuser', password='x-Pass-123')
        api = APIClient()
        self.assertEqual(api.post('/api/token/', {'username': 'pwuser', 'password': 'bad'}, format='json').status_code, 401)
        res = api.post('/api/token/', {'username': 'pwuser', 'password': 'x-Pass-123'}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(list(LoginHistory.objects.order_by('id').values_list('status', flat=True)),
                         [LoginHistory.STATUS_FAILED, LoginHistory.STATUS_SUCCESS])
        refresh = api.post('/api/token/refresh/', {'refresh': res.data['refresh']}, format='json')
        self.assertEqual(refresh.status_code, 200)
