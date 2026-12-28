"""library/services/mpn_google_check.py + gemini_search.py: Google is mocked (no network). Needs PostgreSQL."""
import json
from unittest import mock

import requests
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from core.models import User
from library.models import (
    AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ManufacturerDetails, MpnVerification,
    MpnVerificationHistory, NounMaster, ValueMaster,
)
from library.services import gemini_search as gs, mpn_google_check as gc

URL = '/api/mpn-verify/google/'
PAGE = 'https://www.acmebearings.com/p/BB20630C'
SHOP = 'https://shop.example.com/p'
SHOWS = 'ACME BEARINGS BB20630C'


def spec(name, value, url=PAGE, evidence=None, **kw):
    return {'section': 'ELECTRICAL', 'name': name, 'attribute': '', 'value': value, 'unit': '', 'source_url': url,
            'evidence': evidence or f"{name}: {value} {kw.get('unit', '')}", **kw}


def google(*sources, specs=(), mismatches=(), read=(PAGE, SHOP), found=(), queries=('BB20630C specification',), status=200, text=None):
    """An HTTP answer of the Gemini API; sources = (url, quoted text)."""
    ai = {'sources': [{'url': u, 'type': 'OTHER', 'evidence': e} for u, e in sources],
          'specifications': list(specs), 'mismatches': list(mismatches)}
    resp = mock.Mock(status_code=status)
    resp.json.return_value = {'candidates': [{
        'content': {'parts': [{'text': 'thinking', 'thought': True},
                              {'text': json.dumps(ai) if text is None else text}]},
        'groundingMetadata': {'webSearchQueries': list(queries),
                              'searchEntryPoint': {'renderedContent': '<div>chips</div>'},
                              'groundingChunks': [{'web': {'uri': u, 'title': t}} for u, t in found]},
        'urlContextMetadata': {'urlMetadata': [
            {'retrievedUrl': u, 'urlRetrievalStatus': 'URL_RETRIEVAL_STATUS_SUCCESS'} for u in read]},
    }]} if status == 200 else {'error': {'message': 'bad request'}}
    return resp


class RuleTests(SimpleTestCase):
    def test_specification_is_appended(self):
        self.assertEqual(gc.search_query(' BB20630C '), 'BB20630C specification')
        self.assertEqual(gc.search_query('"6206\t2Z"'), '6206 2Z specification')

    def test_manufacturer(self):
        lt = 'L & T ELECTRICAL& AUTOMATION FZE'
        for text in ('L&T BB20630C', 'by L and T', 'L & T Switchgear'):
            self.assertTrue(gc._shows_manufacturer(lt, text), text)
        for text in ('Havells Electrical Automation', 'volt type', ''):
            self.assertFalse(gc._shows_manufacturer(lt, text), text)
        self.assertTrue(gc._shows_manufacturer('GENERAL ELECTRIC', 'General Electric relay'))
        self.assertFalse(gc._shows_manufacturer('GENERAL ELECTRIC', 'general purpose relay'))

    def test_official_site(self):
        self.assertTrue(gc._is_official('https://www.skf.com/p', 'SKF GmbH', ''))
        self.assertTrue(gc._is_official('https://www.schneider-electric.com/p', 'SCHNEIDER ELECTRIC', ''))
        self.assertFalse(gc._is_official('https://www.skfshop.com/p', 'SKF GmbH', ''))
        self.assertFalse(gc._is_official('https://electricalshop.com', 'L & T ELECTRICAL', ''))
        self.assertTrue(gc._is_official('https://eu.lntswitch.com/x', 'L & T ELECTRICAL', 'https://www.lntswitch.com/'))


@override_settings(MPN_AI_ENGINE='claude', ANTHROPIC_API_KEY='k', GEMINI_API_KEY='test-gemini-key', GEMINI_DAILY_LIMIT=50,
                   GEMINI_RPM=100000)
class GoogleCheckTests(TestCase):
    def setUp(self):
        self.mfr = ManufacturerDetails.objects.create(manufacturer_code='1', manufacturer_name='ACME BEARINGS')
        self.template = ClassificationMaster.objects.create(
            template_id=990001, noun=NounMaster.objects.create(noun_name='TESTBREAKER'))
        for i, name in enumerate(('VOLTAGE RATING', 'COLOUR', 'MOUNTING'), 1):
            ClassificationMasterAttribute.objects.create(
                template=self.template, sequence_number=i, mandatory=i == 1,
                attribute=AttributeMaster.objects.create(attribute_value=name))
        self.black = ValueMaster.objects.create(item_value_description='BLACK', item_value_abbreviation='BLK')
        self.api = APIClient()
        self.api.force_authenticate(User.objects.create_superuser('ann', password='x'))
        for target in (mock.patch('library.services.claude_client.call_claude', side_effect=AssertionError('Claude')),
                       mock.patch.object(gs.time, 'sleep')):
            target.start()
            self.addCleanup(target.stop)

    def post(self, *answers, **extra):
        with mock.patch.object(gs.requests, 'post', side_effect=answers) as self.call:
            return self.api.post(URL, {'manufacturer_id': self.mfr.pk, 'mpn': 'BB20630C', 'item_code': 'X',
                                       'template_id': 990001, **extra}, format='json')

    def result(self, *sources, **kw):
        d = self.post(google(*sources, **kw)).json()
        return d['status'], d['part_ok'], d['manufacturer_ok'], d['source_url']

    def test_verified_with_google_search(self):
        d = self.post(google((SHOP, SHOWS), (PAGE, 'Product BB20630C'))).json()
        body = self.call.call_args.kwargs['json']
        self.assertIn({'google_search': {}}, body['tools'])
        self.assertIn('BB20630C specification', body['contents'][0]['parts'][0]['text'])
        self.assertEqual((d['status'], d['source_url'], d['source_website'], d['source_type']),
                         ('VERIFIED', PAGE, 'acmebearings.com', 'MANUFACTURER'))         # official site first
        self.assertEqual(d['suggestions'], '<div>chips</div>')

    def specs(self, *specs, sources=((PAGE, SHOWS),), **kw):
        d = self.post(google(*sources, specs=specs, **kw)).json()
        return d, {s['name']: s for s in d['specifications']}

    def test_specifications_are_mapped(self):
        d, by = self.specs(spec('Colour', 'Black'), spec('Colour', 'Black'), spec('Poles', '2'),
                           spec('Weight', '5', section='odd'))
        self.assertEqual(len(d['specifications']), 3)               # the repeat is dropped
        self.assertEqual((by['Colour']['status'], by['Colour']['value_id'], by['Colour']['source_url'], by['Colour']['page_read']),
                         ('MATCHED', self.black.pk, PAGE, True))
        self.assertEqual((by['Poles']['status'], by['Poles']['section'], by['Weight']['section']),
                         ('NO_ATTRIBUTE', 'ELECTRICAL', 'TECHNICAL'))
        self.assertEqual(d['not_found'], ['VOLTAGE RATING', 'MOUNTING'])
        self.assertTrue(d['can_fill'])
        self.assertFalse(self.specs(spec('Colour', 'Black'), mismatches=['a bearing'])[0]['can_fill'])

    def test_unit_and_numbers_must_be_the_same(self):
        ValueMaster.objects.create(item_value_description='220-240 VAC', item_value_abbreviation='220-240 VAC')
        rated = spec('Rated operational voltage', '230-240 VAC', attribute='VOLTAGE RATING', unit='VAC')
        row = self.specs(rated)[1]['Rated operational voltage']
        self.assertEqual((row['value'], row['unit'], row['status']), ('230-240', 'VAC', 'NO_VALUE_MATCH'))
        same = ValueMaster.objects.create(item_value_description='230-240VAC', item_value_abbreviation='230-240VAC')
        self.assertEqual(self.specs(rated)[1]['Rated operational voltage']['value_id'], same.pk)

    def test_different_values_need_review_and_repeats_do_not_fill_twice(self):
        _, by = self.specs(spec('Colour', 'Black'), spec('Body', 'White', attribute='COLOUR'))
        self.assertEqual({s['status'] for s in by.values()}, {'REVIEW'})
        _, by = self.specs(spec('Colour', 'Black'), spec('Body', 'Black', attribute='COLOUR'))
        self.assertEqual([s['status'] for s in by.values()], ['MATCHED', 'DUPLICATE'])

    def test_only_shown_values_of_the_exact_part(self):
        d, by = self.specs(spec('Colour', 'Black', evidence='Colour: Red'), spec('Weight', '5', evidence='Pack of 5'),
                           spec('Poles', '2', url='https://unknown.example.com'))
        self.assertEqual((d['status'], by), ('VERIFIED', {}))
        d, by = self.specs(spec('Colour', 'Black', SHOP), sources=((SHOP, 'ACME BEARINGS BB20630CX'),))
        self.assertEqual((d['status'], by), ('PART_MISMATCH', {}))

    def test_distributor_only_without_official_specifications(self):
        both = ((PAGE, SHOWS), (SHOP, SHOWS))
        self.assertEqual(list(self.specs(spec('Poles', '2', SHOP), spec('Colour', 'Black'), sources=both)[1]), ['Colour'])
        self.assertEqual(list(self.specs(spec('Poles', '2', SHOP), sources=both)[1]), ['Poles'])

    def test_malformed_answer(self):
        for bad in ({'sources': 'x', 'specifications': {'a': 1}, 'mismatches': 'y'}, {'sources': [1, None]}, {}):
            self.assertEqual(self.post(google(text=json.dumps(bad))).json()['status'], 'NOT_FOUND')

    def test_mismatches_and_not_found(self):
        self.assertEqual(self.result((SHOP, 'ACME BEARINGS BB20630CX')), ('PART_MISMATCH', False, True, SHOP))
        self.assertEqual(self.result((SHOP, 'OTHERBRAND BB20630C')), ('MFR_MISMATCH', True, False, SHOP))
        # one page with the number, another with the name: never put together to "verified"
        self.assertEqual(self.result((SHOP, 'ACME BEARINGS'), (SHOP + '2', 'OTHER BB20630C'), read=(SHOP, SHOP + '2'))[0],
                         'MFR_MISMATCH')
        self.assertEqual(self.result((SHOP, 'something else')), ('NOT_FOUND', False, False, ''))
        self.assertEqual(self.result(), ('NOT_FOUND', False, False, ''))

    def test_page_google_never_saw_is_ignored(self):
        self.assertEqual(self.result((PAGE, SHOWS), read=())[0], 'NOT_FOUND')

    def test_search_result_that_was_not_read_uses_googles_link(self):
        link = 'https://vertexaisearch.cloud.google.com/grounding-api-redirect/x'
        d = self.post(google((PAGE, SHOWS), read=(), found=[(link, 'acmebearings.com')])).json()
        self.assertEqual((d['status'], d['source_url'], d['source_website']), ('VERIFIED', link, 'acmebearings.com'))
        self.assertIn('was not read', d['message'])

    def test_errors_and_limits(self):
        def status(*answers, **kw):
            return self.post(*answers, **kw).json()['status']
        self.assertEqual(status(google(status=429)), 'QUOTA_EXCEEDED')
        self.assertEqual(status(requests.Timeout(), requests.Timeout()), 'ERROR')
        self.assertEqual(status(google(status=503), google((PAGE, SHOWS))), 'VERIFIED')     # one retry
        self.assertEqual(status(google(status=400)), 'ERROR')
        self.assertEqual(status(google(text='sorry')), 'ERROR')
        self.assertEqual(status(google((PAGE, SHOWS), queries=())), 'ERROR')                # no search was made
        with override_settings(GEMINI_DAILY_LIMIT=1):
            self.assertEqual(status(), 'QUOTA_EXCEEDED')
        with override_settings(GEMINI_API_KEY=''):
            self.assertEqual(status(), 'DISABLED')
        self.assertEqual(self.post(mpn='--').status_code, 400)
        self.assertEqual(self.post(manufacturer_id=999999).status_code, 404)
        self.assertEqual(self.post(template_id=1).status_code, 404)

    def test_api_error_is_shown_and_never_judges_the_part(self):
        def refused(http, message, **error):
            resp = mock.Mock(status_code=http)
            resp.json.return_value = {'error': {'code': http, 'message': message, **error}}
            return resp
        free = 'Quota exceeded for metric: generate_content_free_tier_requests, limit: 0'
        for answer, api, text in (
                (refused(400, 'API key not valid. Please pass a valid API key.'), 'ERROR', 'key is not valid'),
                (refused(403, 'Permission denied'), 'ERROR', 'no access'),
                (refused(429, free), 'ERROR', 'Billing is not enabled'),
                (refused(429, 'You exceeded your current quota'), 'QUOTA_EXCEEDED', 'quota exceeded'),
                (refused(404, 'models/x is not found'), 'ERROR', 'GEMINI_MODEL'),
                (refused(400, 'google_search is not supported'), 'ERROR', 'grounding is not available')):
            d = self.post(answer).json()
            self.assertEqual(d['api_status'], api, text)
            self.assertIn(text, d['message'])
            self.assertIn(answer.json()['error']['message'], d['api_detail'])
            self.assertIn(d['status'], ('ERROR', 'QUOTA_EXCEEDED'))
        d = self.post(requests.ConnectionError(), requests.ConnectionError()).json()
        self.assertEqual((d['api_status'], d['api_detail']), ('ERROR', 'Connection failed'))
        self.assertEqual(self.post(google((PAGE, SHOWS), queries=())).json()['api_status'], 'ERROR')
        self.assertEqual(self.post(google()).json()['api_status'], 'CONNECTED')
        with override_settings(GEMINI_API_KEY='SECRET'):
            self.assertNotIn('SECRET', self.post(refused(400, 'bad SECRET')).content.decode())

    def test_automatic_verification_is_not_affected(self):
        self.post(google((PAGE, SHOWS)))
        record, history = MpnVerification.objects.get(), MpnVerificationHistory.objects.get()
        self.assertEqual((record.status, record.expires_at), ('UNVERIFIED', None))      # its own run still follows
        self.assertEqual((history.triggered_by, history.gemini_called), ('google', False))
        r = self.api.get('/api/mpn-verify/history/', {'manufacturer_id': self.mfr.pk, 'mpn': 'BB20630C'})
        self.assertEqual(r.json(), [])
