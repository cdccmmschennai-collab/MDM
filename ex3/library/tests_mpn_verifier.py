"""Tests for library/services/mpn_verifier.py. Gemini and web pages are mocked: no network, no API quota."""
from unittest import mock

from django.test import SimpleTestCase

from library.services import mpn_verifier as m


def page(url, text, status=200, ctype='text/html'):
    return {'requested_url': url, 'final_url': url, 'http_status': status, 'content_type': ctype,
            'text': text, 'error': '' if status == 200 else f'HTTP {status}'}


class MpnPatternTests(SimpleTestCase):
    def test_separator_variants_match(self):
        p = m.mpn_pattern('6206-2Z/C3')
        for text in ['SKF 6206-2Z/C3 bearing', '6206 2Z C3', '62062ZC3']:
            self.assertTrue(p.search(text), text)

    def test_look_alike_part_numbers_rejected(self):
        p = m.mpn_pattern('6206-2Z')
        for text in ['6206-2Z/C3', '16206-2Z', '6206-2ZC3', '6206-2RS']:
            self.assertFalse(p.search(text), text)


class ParseJsonTests(SimpleTestCase):
    def test_code_fence_and_surrounding_text(self):
        self.assertEqual(m._parse_json('```json\n{"a": 1}\n```'), {'a': 1})
        self.assertEqual(m._parse_json('Here: {"b": 2} done'), {'b': 2})
        self.assertIsNone(m._parse_json('no json'))


class EvidenceTests(SimpleTestCase):
    def setUp(self):
        # no real browser / web search in unit tests
        patcher = mock.patch('library.services.web_reader.available', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    AI = {
        'exists': True,
        'product_name': 'Deep groove ball bearing',
        'sources': [{'url': 'https://www.skf.com/p/6206-2Z', 'type': 'MANUFACTURER'}],
        'attributes': [
            {'name': 'TYPE', 'value': 'DEEP GROOVE', 'source_url': 'https://www.skf.com/p/6206-2Z'},
            {'name': 'SEAL TYPE', 'value': 'CONTACT SEAL', 'source_url': 'https://www.skf.com/p/6206-2Z'},
        ],
        'mismatches': [],
    }

    def run_check(self, ai, pages, ai_grounded=False):
        with mock.patch.object(m, 'fetch_page', side_effect=lambda url: pages[url]):
            checked, texts = m._check_sources(ai, [], '6206-2Z', 'SKF')
        specs = m._verify_attributes(ai, checked, texts)
        return checked, specs, m._decide_status(ai, checked, specs, ai_grounded=ai_grounded)

    def test_official_page_with_mpn_is_verified_and_only_supported_values_kept(self):
        pages = {'https://www.skf.com/p/6206-2Z': page('https://www.skf.com/p/6206-2Z',
                 'SKF 6206-2Z Deep groove ball bearing. Type: Deep groove. Shields both sides.')}
        _, specs, (status, _) = self.run_check(self.AI, pages)
        self.assertEqual(status, 'VERIFIED')
        by_name = {s['name']: s for s in specs}
        self.assertTrue(by_name['TYPE']['verified'])
        self.assertFalse(by_name['SEAL TYPE']['verified'])   # value not on the page -> not used

    def test_page_without_mpn_is_unverified(self):
        pages = {'https://www.skf.com/p/6206-2Z': page('https://www.skf.com/p/6206-2Z', 'SKF bearings catalogue 6206-2RS')}
        _, specs, (status, _) = self.run_check(self.AI, pages)
        self.assertEqual(status, 'UNVERIFIED')
        self.assertFalse(any(s['verified'] for s in specs))

    def test_distributor_only_is_partial(self):
        url = 'https://www.example-distributor.com/skf-6206-2z'
        ai = {**self.AI, 'sources': [{'url': url, 'type': 'DISTRIBUTOR'}],
              'attributes': [{'name': 'TYPE', 'value': 'DEEP GROOVE', 'source_url': url}]}
        pages = {url: page(url, 'SKF 6206-2Z deep groove ball bearing')}
        _, specs, (status, _) = self.run_check(ai, pages)
        self.assertEqual(status, 'PARTIAL')
        self.assertTrue(specs[0]['verified'])

    def test_unreachable_source_is_unverified(self):
        pages = {'https://www.skf.com/p/6206-2Z': page('https://www.skf.com/p/6206-2Z', '', status=403)}
        _, _, (status, _) = self.run_check(self.AI, pages)
        self.assertEqual(status, 'UNVERIFIED')

    def test_ai_says_missing_and_no_page_shows_it_is_invalid(self):
        ai = {'exists': False, 'sources': [], 'attributes': []}
        _, _, (status, _) = self.run_check(ai, {}, ai_grounded=True)
        self.assertEqual(status, 'INVALID')

    def test_ai_memory_alone_never_makes_invalid(self):
        ai = {'exists': False, 'sources': [], 'attributes': []}
        _, _, (status, _) = self.run_check(ai, {}, ai_grounded=False)
        self.assertEqual(status, 'UNVERIFIED')

    def test_conflicting_values_need_review(self):
        url2 = 'https://www.skf.com/datasheet/6206-2Z'
        ai = {**self.AI, 'sources': self.AI['sources'] + [{'url': url2, 'type': 'DATASHEET'}],
              'attributes': [
                  {'name': 'CAGE MATERIAL', 'value': 'STEEL', 'source_url': 'https://www.skf.com/p/6206-2Z'},
                  {'name': 'CAGE MATERIAL', 'value': 'BRASS', 'source_url': url2},
              ]}
        pages = {
            'https://www.skf.com/p/6206-2Z': page('https://www.skf.com/p/6206-2Z', 'SKF 6206-2Z cage steel'),
            url2: page(url2, 'SKF 6206-2Z cage brass'),
        }
        _, _, (status, _) = self.run_check(ai, pages)
        self.assertEqual(status, 'REVIEW')


class GeminiQuotaTests(SimpleTestCase):
    def test_daily_429_is_not_retried(self):
        resp = mock.Mock(status_code=429)
        resp.json.return_value = {'error': {'message': 'Quota exceeded for GenerateRequestsPerDay', 'details': []}}
        with mock.patch.object(m.requests, 'post', return_value=resp) as post, \
                mock.patch.object(m, '_throttle'), \
                self.settings(GEMINI_API_KEY='x', GEMINI_MODEL='m', GEMINI_USE_SEARCH='on'):
            with self.assertRaises(m.GeminiQuotaError):
                m.call_gemini('prompt')
        self.assertEqual(post.call_count, 1)

    def test_auto_mode_falls_back_to_plain_when_search_refused(self):
        refused = mock.Mock(status_code=429)
        refused.json.return_value = {'error': {'message': 'You exceeded your current quota', 'details': []}}
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {'candidates': [{'content': {'parts': [{'text': '{"exists": null}'}]}}]}
        with mock.patch.object(m.requests, 'post', side_effect=[refused, ok]) as post, \
                mock.patch.object(m, '_throttle'), \
                mock.patch.object(m.cache, 'get', return_value=None), mock.patch.object(m.cache, 'set') as cache_set, \
                self.settings(GEMINI_API_KEY='x', GEMINI_MODEL='m', GEMINI_USE_SEARCH='auto'):
            ai, grounding, _, search_used = m.call_gemini('with search', 'no search')
        self.assertEqual(ai, {'exists': None})
        self.assertFalse(search_used)
        self.assertIn('tools', post.call_args_list[0].kwargs['json'])
        self.assertNotIn('tools', post.call_args_list[1].kwargs['json'])
        self.assertEqual(post.call_args_list[1].kwargs['json']['contents'][0]['parts'][0]['text'], 'no search')
        cache_set.assert_called_once()


class BrowserFallbackTests(SimpleTestCase):
    def test_search_result_confirms_part_when_gemini_link_is_empty(self):
        """Gemini's link gives an empty page (JavaScript site); the plain web search finds the official page."""
        gem = 'https://www.skf.com/guess'
        real = 'https://www.skf.com/group/products/6206-2Z-C3'
        ai = {'exists': True, 'sources': [{'url': gem, 'type': 'MANUFACTURER'}], 'attributes': []}

        class FakeBrowser:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            queries = []
            def search(self, query, max_results=6):
                FakeBrowser.queries.append(query)
                return [{"url": "https://www.bing.com/ck/a?x", "title": "6206-2Z/C3 | SKF", "card": "skf.com 6206-2Z/C3"}]
            def read(self, url):
                if url == gem:   # Gemini's link stays empty in the browser too
                    return {**page(gem, 'SKF'), 'requested_url': url, 'via': 'browser'}
                return {**page(real, 'SKF 6206-2Z/C3 Deep groove ball bearing'), 'requested_url': url, 'via': 'browser'}

        with mock.patch.object(m, 'fetch_page', return_value=page(gem, 'SKF')),                 mock.patch('library.services.web_reader.available', return_value=True),                 mock.patch('library.services.web_reader.search_enabled', return_value=True),                 mock.patch('library.services.web_reader.BrowserSession', FakeBrowser):
            checked, _ = m._check_sources(ai, [], '62062ZC3', 'SKF')
        self.assertEqual(FakeBrowser.queries, ['SKF "62062ZC3"'])   # confirmed by the first query
        self.assertEqual(m._decide_status(ai, checked, [])[0], 'VERIFIED')
        self.assertTrue(any(c['origin'] == 'search' and c['passed'] and c['url'] == real for c in checked))


class SearchQueryTests(SimpleTestCase):
    def test_gemini_identification_first_then_manufacturer_then_part(self):
        ai = {'exists': True, 'product_name': 'SKF 6206-2Z/C3 Deep groove ball bearing'}
        self.assertEqual(m._search_queries(ai, '62062ZC3', 'SKF'),
                         ['SKF 6206-2Z/C3 Deep groove ball bearing', 'SKF "62062ZC3"', '"62062ZC3"'])

    def test_without_gemini_or_when_gemini_says_part_does_not_exist(self):
        self.assertEqual(m._search_queries(None, '62062ZC3', 'SKF'), ['SKF "62062ZC3"', '"62062ZC3"'])
        ai = {'exists': False, 'product_name': 'Something else'}
        self.assertEqual(m._search_queries(ai, '62062ZC3', 'SKF'), ['SKF "62062ZC3"', '"62062ZC3"'])

    def test_quotes_and_newlines_are_cleaned(self):
        ai = {'exists': True, 'product_name': 'A "B"\nC'}
        self.assertEqual(m._search_queries(ai, '62062ZC3', '')[0], 'A B C')


class ModeTests(SimpleTestCase):
    def test_gemini_off_by_default_even_with_key(self):
        with self.settings(GEMINI_API_KEY='x', MPN_USE_GEMINI=False):
            self.assertFalse(m.gemini_enabled())
        with self.settings(GEMINI_API_KEY='x', MPN_USE_GEMINI=True):
            self.assertTrue(m.gemini_enabled())

    def test_enabled_without_key_when_search_available(self):
        with self.settings(GEMINI_API_KEY='', MPN_USE_GEMINI=False),                 mock.patch('library.services.web_reader.search_enabled', return_value=True):
            self.assertTrue(m.is_enabled())
        with self.settings(GEMINI_API_KEY='', MPN_USE_GEMINI=False),                 mock.patch('library.services.web_reader.search_enabled', return_value=False):
            self.assertFalse(m.is_enabled())


class ConfirmTests(SimpleTestCase):
    def setUp(self):
        patcher = mock.patch('library.services.web_reader.available', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_link_showing_part_passes_official(self):
        url = 'https://www.skf.com/p/6206-2Z-C3'
        with mock.patch.object(m, 'fetch_page', return_value=page(url, 'SKF 6206-2Z/C3 bearing')):
            entry = m._read_for_confirmation(url, '62062ZC3', 'SKF')
        self.assertTrue(entry['passed'])
        self.assertEqual(entry['source_type'], 'MANUFACTURER')

    def test_wrong_link_is_rejected_with_reason_and_manual_option(self):
        url = 'https://www.skf.com/p/other'
        mfr = mock.Mock(pk=1, manufacturer_name='SKF', manufacturer_code='1')
        with mock.patch.object(m, 'fetch_page', return_value=page(url, 'SKF 6206-2RS bearing')), \
                mock.patch.object(m, '_is_public_url', return_value=True), \
                mock.patch.object(m.ManufacturerDetails.objects, 'get', return_value=mfr):
            data, error = m.confirm_by_user(1, '62062ZC3', url)
        self.assertIsNone(data)
        self.assertFalse(error['ok'])
        self.assertTrue(error['can_confirm_manually'])
        self.assertIn('62062ZC3', error['message'])

    def test_non_public_link_refused(self):
        with mock.patch.object(m.ManufacturerDetails.objects, 'get', return_value=mock.Mock()):
            data, error = m.confirm_by_user(1, '62062ZC3', 'http://127.0.0.1/admin')
        self.assertIsNone(data)
        self.assertFalse(error['ok'])


class DistributorRuleTests(SimpleTestCase):
    def _checked(self, urls):
        return [{'url': u, 'passed': True, 'source_type': 'DISTRIBUTOR', 'mpn_found': True} for u in urls]

    def test_three_different_shops_verify(self):
        checked = self._checked(['https://a-shop.com/x', 'https://www.b-pumps.com/y', 'https://store.c-parts.net/z'])
        status, message = m._decide_status({}, checked, [])
        self.assertEqual(status, 'VERIFIED')
        self.assertIn('3 different distributor websites', message)

    def test_same_shop_twice_counts_once(self):
        checked = self._checked(['https://a-shop.com/x', 'https://www.a-shop.com/y', 'https://b-pumps.com/z'])
        self.assertEqual(m._decide_status({}, checked, [])[0], 'PARTIAL')
