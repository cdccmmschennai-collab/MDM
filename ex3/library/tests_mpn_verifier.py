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
        with self.settings(GEMINI_API_KEY='x', MPN_USE_GEMINI=True, MPN_AI_ENGINE='gemini'):
            self.assertTrue(m.gemini_enabled())

    def test_ollama_engine_turns_gemini_off(self):
        with self.settings(GEMINI_API_KEY='x', MPN_USE_GEMINI=True, MPN_AI_ENGINE='ollama'):
            self.assertFalse(m.gemini_enabled())
            self.assertTrue(m.ollama_enabled())

    def test_enabled_without_key_when_search_available(self):
        with self.settings(GEMINI_API_KEY='', MPN_USE_GEMINI=False),                 mock.patch('library.services.web_reader.search_enabled', return_value=True):
            self.assertTrue(m.is_enabled())
        with self.settings(GEMINI_API_KEY='', MPN_USE_GEMINI=False, MPN_AI_ENGINE='gemini'),                 mock.patch('library.services.web_reader.search_enabled', return_value=False):
            self.assertFalse(m.is_enabled())


class ConfirmTests(SimpleTestCase):
    """Server-side page check (engines other than Claude); Claude mode: ClaudeOnlyTests."""

    def setUp(self):
        patcher = mock.patch('library.services.web_reader.available', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        engine = self.settings(MPN_AI_ENGINE='gemini')      # never call the paid Claude API from tests
        engine.enable()
        self.addCleanup(engine.disable)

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


# ---------------------------------------------------------------------------
# Local model (MPN_AI_ENGINE=ollama) and the manufacturer's own website
# ---------------------------------------------------------------------------

class ManufacturerSiteTests(SimpleTestCase):
    def test_entered_website_counts_as_official(self):
        # "Schaeffler" is not in "fag.de": only the website field makes it official
        self.assertFalse(m._is_official_domain('https://medias.fag.de/p/6206', 'Schaeffler'))
        self.assertTrue(m._is_official_domain('https://medias.fag.de/p/6206', 'Schaeffler', 'fag.de'))
        self.assertFalse(m._is_official_domain('https://notfag.de/p', 'Schaeffler', 'fag.de'))

    def test_site_query_first(self):
        self.assertEqual(m._search_queries(None, '62062ZC3', 'SKF', 'skf.com')[0], 'site:skf.com "62062ZC3"')

    def test_search_page_results_followed_but_search_page_itself_never_a_source(self):
        real = 'https://www.skf.com/group/products/6206-2Z-C3'

        class FakeBrowser:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            opened = []
            def links(self, url):
                FakeBrowser.opened.append(url)
                return [{'url': real, 'title': '6206-2Z/C3 Deep groove ball bearing'},
                        {'url': 'https://www.skf.com/about', 'title': 'About SKF'}]
            def read(self, url):
                FakeBrowser.opened.append(url)
                return {**page(url, 'SKF 6206-2Z/C3 Deep groove ball bearing'), 'via': 'browser'}
            def search(self, query, max_results=6):
                raise AssertionError('web search not needed: the manufacturer site confirmed the part')

        site = {'website': 'skf.com', 'search_url': 'https://www.skf.com/search?q={mpn}'}
        with mock.patch('library.services.web_reader.available', return_value=True), \
                mock.patch('library.services.web_reader.search_enabled', return_value=True), \
                mock.patch('library.services.web_reader.BrowserSession', FakeBrowser):
            checked, _ = m._check_sources(None, [], '62062ZC3', 'SKF', site)
        self.assertEqual(FakeBrowser.opened, ['https://www.skf.com/search?q=62062ZC3', real])  # /about not opened
        self.assertEqual([(c['url'], c['origin'], c['source_type'], c['passed']) for c in checked],
                         [(real, 'manufacturer', 'MANUFACTURER', True)])


class ManufacturerProductPageTests(SimpleTestCase):
    """{mpn} in the path = the product page itself is read; a 404 page never counts."""

    def run_site(self, status, text):
        class FakeBrowser:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def links(self, url): raise AssertionError('a product page address is read, not searched')
            def read(self, url):
                return {**page(url, text, status=status), 'via': 'browser'}
            def search(self, query, max_results=6): return []

        site = {'website': 'se.com', 'search_url': 'https://www.se.com/ae/en/product/{mpn}/'}
        with mock.patch('library.services.web_reader.available', return_value=True),                 mock.patch('library.services.web_reader.search_enabled', return_value=False),                 mock.patch('library.services.web_reader.BrowserSession', FakeBrowser):
            return m._check_sources(None, [], 'A9F54220', 'SCHNEIDER ELECTRIC', site)[0]

    def test_product_page_confirms_part(self):
        checked = self.run_site(200, 'Schneider Electric Acti9 iC60H 2P 20A C Miniature Circuit breaker A9F54220')
        self.assertEqual([(c['url'], c['source_type'], c['passed']) for c in checked],
                         [('https://www.se.com/ae/en/product/A9F54220/', 'MANUFACTURER', True)])

    def test_not_found_page_repeating_the_part_number_does_not_count(self):
        checked = self.run_site(404, 'Schneider Electric: product A9F54220 not found')
        self.assertFalse(checked[0]['passed'])


class OwnSiteRulesTests(SimpleTestCase):
    def test_page_on_entered_website_confirms_brand_name_variants(self):
        # "MERLIN GERIN (SCHNEIDER ELECTRIC )" parts: se.com pages only say "Schneider Electric"
        p = page('https://www.se.com/ae/en/product/LV429690/x', 'Compact NSX100H LV429690 Schneider Electric')
        cand = {'url': p['requested_url']}
        pattern = m.mpn_pattern('LV429690')
        self.assertTrue(m._evaluate(cand, p, pattern, 'MERLIN GERIN (SCHNEIDER ELECTRIC )', 'manufacturer', 'se.com')['passed'])
        # without the website entered, the old rule applies (name must be on the page)
        self.assertFalse(m._evaluate(cand, p, pattern, 'MERLIN GERIN (SCHNEIDER ELECTRIC )', 'search')['passed'])

    def test_other_search_pages_in_results_are_not_followed(self):
        class FakeBrowser:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def links(self, url):
                return [{'url': 'https://www.skf.com/in/search-results?q=7309BECBP', 'title': '7309BECBP'},
                        {'url': 'https://www.skf.com/group/filter?term=7309BECBP', 'title': 'Results'}]
            def read(self, url): raise AssertionError(f'should not open {url}')
            def search(self, query, max_results=6): return []

        site = {'website': 'skf.com', 'search_url': 'https://www.skf.com/group/search-results?q={mpn}'}
        with mock.patch('library.services.web_reader.available', return_value=True),                 mock.patch('library.services.web_reader.search_enabled', return_value=False),                 mock.patch('library.services.web_reader.BrowserSession', FakeBrowser):
            checked, _ = m._check_sources(None, [], '7309BECBP', 'SKF', site)
        self.assertEqual(checked, [])


class OllamaReadTests(SimpleTestCase):
    URL = 'https://www.skf.com/p/6206-2Z-C3'
    TEXT = 'SKF 6206-2Z/C3 deep groove ball bearing. Bore diameter 30 mm. Outside diameter 62 mm.'
    CTX = {'manufacturer_name': 'SKF', 'manufacturer_code': '1', 'mpn': '62062ZC3', 'short_desc': 'BEARING,BALL',
           'noun': 'BEARING', 'modifier1': 'BALL', 'modifier2': '', 'modifier3': '',
           'mandatory_attributes': ['INSIDE DIAMETER']}

    def checked(self, passed=True):
        return [{'url': self.URL, 'requested_url': self.URL, 'passed': passed, 'source_type': 'MANUFACTURER',
                 'title': 'SKF', 'mpn_found': passed, 'manufacturer_found': passed}]

    def test_prompt_holds_only_confirmed_page_text(self):
        other = 'https://shop.example.com/x'
        checked = self.checked() + [{'url': other, 'requested_url': other, 'passed': False,
                                     'source_type': 'DISTRIBUTOR', 'title': ''}]
        prompt = m.build_extract_prompt(self.CTX, checked, {self.URL: self.TEXT, other: 'SECRET OTHER TEXT'})
        self.assertIn('Bore diameter 30 mm', prompt)
        self.assertIn(self.URL, prompt)
        self.assertNotIn('SECRET OTHER TEXT', prompt)

    def test_invented_value_is_not_accepted(self):
        ai = {'product_name': 'Deep groove ball bearing', 'attributes': [
            {'name': 'INSIDE DIAMETER', 'value': '30 mm', 'source_url': self.URL},
            {'name': 'WIDTH', 'value': '16 mm', 'source_url': self.URL}]}       # not on the page
        history, record = {'error': ''}, mock.Mock()
        with mock.patch('library.services.ollama_client.call_ollama', return_value=(ai, '{}')):
            out = m._ollama_read(self.CTX, self.checked(), {self.URL: self.TEXT}, history, record)
        specs = m._verify_attributes(out, self.checked(), {self.URL: self.TEXT})
        self.assertEqual([(s['name'], s['verified']) for s in specs], [('INSIDE DIAMETER', True), ('WIDTH', False)])
        self.assertTrue(record.model_used.startswith('ollama:'))

    def test_nothing_confirmed_means_no_model_call(self):
        with mock.patch('library.services.ollama_client.call_ollama') as call:
            out = m._ollama_read(self.CTX, self.checked(passed=False), {}, {'error': ''}, mock.Mock())
        self.assertIsNone(out)
        call.assert_not_called()

    def test_ollama_down_is_recorded_and_status_still_from_evidence(self):
        from library.services.ollama_client import OllamaError
        history = {'error': ''}
        with mock.patch('library.services.ollama_client.call_ollama', side_effect=OllamaError('Ollama not reachable')):
            out = m._ollama_read(self.CTX, self.checked(), {self.URL: self.TEXT}, history, mock.Mock())
        self.assertIsNone(out)
        self.assertEqual(history['error'], 'Ollama not reachable')
        self.assertEqual(m._decide_status(out, self.checked(), [])[0], 'VERIFIED')

    def test_client_reports_missing_model_and_connection_errors(self):
        from library.services import ollama_client as oc
        with mock.patch.object(oc.requests, 'post', return_value=mock.Mock(status_code=404)):
            with self.assertRaisesRegex(oc.OllamaError, 'not installed'):
                oc.call_ollama('x')
        with mock.patch.object(oc.requests, 'post', side_effect=oc.requests.ConnectionError()):
            with self.assertRaisesRegex(oc.OllamaError, 'not reachable'):
                oc.call_ollama('x')
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {'message': {'content': '{"product_name": "P"}'}}
        with mock.patch.object(oc.requests, 'post', return_value=ok) as post:
            self.assertEqual(oc.call_ollama('x')[0], {'product_name': 'P'})
        self.assertEqual(post.call_args.kwargs['json']['format'], 'json')


# ---------------------------------------------------------------------------
# Claude engine (MPN_AI_ENGINE=claude) - Anthropic API mocked, no cost
# ---------------------------------------------------------------------------

def claude_response(content, stop='end_turn', searches=1):
    usage = mock.Mock(input_tokens=100, output_tokens=50, server_tool_use=mock.Mock(web_search_requests=searches))
    return mock.Mock(content=content, stop_reason=stop, usage=usage, model='claude-opus-5-5', _request_id='req_1')


def block(**kw):
    b = mock.Mock(**kw)
    b.to_dict.return_value = {k: v for k, v in kw.items() if isinstance(v, str)}
    return b


class ClaudeClientTests(SimpleTestCase):
    URL = 'https://www.se.com/ae/en/product/A9F54220/'

    def run_call(self, responses):
        from library.services import claude_client as cc
        fake = mock.Mock()
        fake.beta.messages.create.side_effect = responses
        with mock.patch.object(cc, '_get_client', return_value=fake):
            return cc.call_claude('prompt'), fake

    def test_answer_json_and_found_pages(self):
        search = block(type='web_search_tool_result', content=[mock.Mock(url=self.URL, title='A9F54220 | SE')])
        answer = block(type='text', text='{"exists": true, "product_name": "iC60H"}')
        result, fake = self.run_call([claude_response([search, answer])])
        self.assertEqual(result['ai']['product_name'], 'iC60H')
        self.assertEqual(result['sources'], [{'url': self.URL, 'title': 'A9F54220 | SE'}])
        self.assertEqual(result['searches'], 1)
        kwargs = fake.beta.messages.create.call_args.kwargs
        self.assertEqual(kwargs['tools'][0]['type'], 'web_search_20260209')
        self.assertEqual(kwargs['fallbacks'], 'default')
        self.assertNotIn('thinking', kwargs)     # Opus 5.5: thinking is always on; effort controls depth

    def test_pause_turn_is_resumed_with_the_same_turn(self):
        first = claude_response([block(type='server_tool_use', id='s1')], stop='pause_turn')
        second = claude_response([block(type='text', text='{"exists": null}')])
        result, fake = self.run_call([first, second])
        self.assertEqual(result['ai'], {'exists': None})
        messages = fake.beta.messages.create.call_args_list[1].kwargs['messages']
        self.assertEqual([m['role'] for m in messages], ['user', 'assistant'])   # no extra "continue" message

    def test_errors_are_clear(self):
        import anthropic
        from library.services import claude_client as cc
        req = mock.Mock()
        auth = anthropic.AuthenticationError('bad', response=mock.Mock(status_code=401, request=req, headers={}), body=None)
        with self.assertRaisesRegex(cc.ClaudeError, 'not valid'):
            self.run_call([auth])
        with self.assertRaisesRegex(cc.ClaudeError, 'declined'):
            self.run_call([claude_response([], stop='refusal')])


class ClaudeEngineTests(SimpleTestCase):
    def test_engine_switch(self):
        with self.settings(MPN_AI_ENGINE='claude', ANTHROPIC_API_KEY='k', GEMINI_API_KEY='x', MPN_USE_GEMINI=True):
            self.assertTrue(m.claude_enabled())
            self.assertFalse(m.gemini_enabled())
            self.assertTrue(m.is_enabled())
        with self.settings(MPN_AI_ENGINE='claude', ANTHROPIC_API_KEY=''):
            self.assertFalse(m.claude_enabled())

    def test_prompt_names_claude_tools_and_errors_are_recorded(self):
        from library.services.claude_client import ClaudeQuotaError
        ctx = {'manufacturer_name': 'SCHNEIDER ELECTRIC', 'manufacturer_code': '1', 'mpn': 'A9F54220',
               'short_desc': '', 'noun': '', 'modifier1': '', 'modifier2': '', 'modifier3': '',
               'mandatory_attributes': []}
        with mock.patch('library.services.claude_client.call_claude',
                        return_value={'ai': {'exists': True}, 'sources': [{'url': 'u', 'title': ''}],
                                      'pages': [], 'raw': '{}', 'searches': 2}) as call:
            ai, sources, pages, grounded = m._claude_ask(ctx, {'error': ''})
        self.assertIn('web_search tool', call.call_args.args[0])
        self.assertNotIn('Google Search', call.call_args.args[0])
        self.assertIn('ONLY clear contradictions', call.call_args.args[0])
        self.assertTrue(grounded)
        self.assertIn('Open every page you list', call.call_args.args[0])
        from library.services.claude_client import ClaudeError
        history = {'error': ''}
        with mock.patch('library.services.claude_client.call_claude', side_effect=ClaudeError('network')):
            self.assertEqual(m._claude_ask(ctx, history), (None, [], [], False))
        self.assertEqual(history['error'], 'network')
        with mock.patch('library.services.claude_client.call_claude', side_effect=ClaudeQuotaError('no credit')):
            with self.assertRaises(ClaudeQuotaError):      # quota stops the run (nothing else is tried)
                m._claude_ask(ctx, {'error': ''})


class ClaudeOnlyTests(SimpleTestCase):
    """MPN_AI_ENGINE=claude: Claude alone searches and reads; this server downloads nothing."""
    NTN = 'https://eshop.ntn-snr.com/en/product/6212CM-NTN/6212CM'

    def test_pdf_and_text_pages_from_claude(self):
        import base64
        from library.services import claude_client as cc
        text_doc = mock.Mock(type='web_fetch_tool_result', content=mock.Mock(
            type='web_fetch_result', url='https://a.com/p',
            content=mock.Mock(title='P', source=mock.Mock(type='text', data='SKF  6206-2Z/C3', media_type='text/plain'))))
        pdf_doc = mock.Mock(type='web_fetch_tool_result', content=mock.Mock(
            type='web_fetch_result', url='https://a.com/d.pdf',
            content=mock.Mock(title='D', source=mock.Mock(type='base64', data=base64.b64encode(b'%PDF').decode()))))
        with mock.patch('library.services.mpn_verifier._pdf_to_text', return_value='PDF TEXT'):
            pages = cc._documents([text_doc, pdf_doc])
        self.assertEqual([(p['url'], p['text'], p['content_type']) for p in pages],
                         [('https://a.com/p', 'SKF 6206-2Z/C3', 'text/plain'),
                          ('https://a.com/d.pdf', 'PDF TEXT', 'application/pdf')])

    def test_evidence_from_claude_pages_and_search_results_only(self):
        pages = [{'url': self.NTN, 'title': 'NTN', 'text': 'Please enable JavaScript', 'content_type': 'text/plain'},
                 {'url': 'https://shop.example.com/x', 'title': 'x', 'text': 'NTN 6212CM bearing in stock',
                  'content_type': 'text/html'}]
        results = [{'url': self.NTN, 'title': '6212CM | NTN'}, {'url': 'https://other.com/y', 'title': 'Unrelated'}]
        with mock.patch.object(m, 'fetch_page', side_effect=AssertionError('no own download')), \
                mock.patch.object(m, '_check_sources', side_effect=AssertionError('no own search')):
            checked, texts = m._claude_evidence('6212CM', 'NTN BEARING CORPORATION', '', pages, results)
        by_url = {c['url']: c for c in checked}
        # JavaScript shop: the page text is empty of the part, but Claude's search result shows it
        self.assertTrue(by_url[self.NTN]['passed'])
        self.assertEqual(by_url[self.NTN]['source_type'], 'MANUFACTURER')
        self.assertTrue(by_url[self.NTN]['snippet'].startswith('Search result:'))
        self.assertTrue(by_url['https://shop.example.com/x']['passed'])          # read by Claude
        self.assertFalse(by_url['https://other.com/y']['passed'])
        self.assertEqual(m._decide_status(None, checked, [])[0], 'VERIFIED')

    def test_verify_never_uses_own_search_and_quota_stops(self):
        from library.services.claude_client import ClaudeQuotaError
        from library.models import ManufacturerDetails
        man = ManufacturerDetails(id=1, manufacturer_name='NTN', manufacturer_code='1')
        empty = mock.MagicMock()
        empty.filter.return_value.first.return_value = None
        with self.settings(MPN_AI_ENGINE='claude', ANTHROPIC_API_KEY='k', CLAUDE_DAILY_LIMIT=5), \
                mock.patch.object(m, 'calls_today', return_value=0), \
                mock.patch.object(m.MpnVerification, 'objects', empty), \
                mock.patch.object(m, '_context', return_value={'mpn': '6212CM'}), \
                mock.patch.object(m, 'build_prompt', return_value='p'), \
                mock.patch.object(m, '_check_sources', side_effect=AssertionError('no own search')), \
                mock.patch('library.services.claude_client.call_claude', side_effect=ClaudeQuotaError('no credit')):
            record, extra = m.verify(man, '6212CM', force=True)
        self.assertIsNone(record)
        self.assertEqual(extra['status_override'], m.QUOTA_EXCEEDED)
        with self.settings(MPN_AI_ENGINE='claude', ANTHROPIC_API_KEY='k', CLAUDE_DAILY_LIMIT=0), \
                mock.patch.object(m, 'calls_today', return_value=0), \
                mock.patch.object(m.MpnVerification, 'objects', empty):
            self.assertEqual(m.verify(man, '6212CM', force=True)[1]['status_override'], m.QUOTA_EXCEEDED)

    def test_only_claude_enables_verification(self):
        with self.settings(MPN_AI_ENGINE='claude', ANTHROPIC_API_KEY=''), \
                mock.patch('library.services.web_reader.search_enabled', return_value=True):
            self.assertFalse(m.is_enabled())        # no key: no fallback to web search

    def test_user_link_is_read_by_claude(self):
        page = {'requested_url': self.NTN, 'final_url': self.NTN, 'http_status': 200, 'content_type': 'text/plain',
                'text': 'NTN 6212CM deep groove ball bearing', 'title': 'NTN', 'via': 'claude', 'error': ''}
        with self.settings(MPN_AI_ENGINE='claude'), \
                mock.patch.object(m, 'fetch_page', side_effect=AssertionError('no own download')), \
                mock.patch('library.services.claude_client.read_page', return_value=page):
            entry = m._read_for_confirmation(self.NTN, '6212CM', 'NTN BEARING CORPORATION')
        self.assertTrue(entry['passed'])


# ---------------------------------------------------------------------------
# search priority: 1. Part number + Manufacturer, 2. Part number + Class, 3. Part number only
# ---------------------------------------------------------------------------

class SearchPriorityTests(SimpleTestCase):
    def test_tiers_in_order(self):
        tiers = m._search_tiers(None, 'A9F54220', 'SCHNEIDER ELECTRIC', 'se.com', 'BREAKER CIRCUIT')
        self.assertEqual(tiers, [
            (1, ['site:se.com "A9F54220"', 'SCHNEIDER ELECTRIC "A9F54220"']),
            (2, ['"A9F54220" BREAKER CIRCUIT']),
            (3, ['"A9F54220"']),
        ])

    def test_no_class_skips_tier_two(self):
        self.assertEqual([t for t, _ in m._search_tiers(None, 'X1', 'ACME')], [1, 3])

    def run_search(self, pages_by_query):
        """pages_by_query: query -> [(url, page text)]; returns (checked, queries searched in order)."""
        searched = []

        class FakeBrowser:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def links(self, url): return []
            def read(self, url):
                for results in pages_by_query.values():
                    for u, text in results:
                        if u == url:
                            return {**page(url, text), 'via': 'browser'}
                return {**page(url, '', status=404), 'via': 'browser'}
            def search(self, query, max_results=6):
                searched.append(query)
                return [{'url': u, 'title': text[:60], 'card': text} for u, text in pages_by_query.get(query, [])]

        with mock.patch('library.services.web_reader.available', return_value=True), \
                mock.patch('library.services.web_reader.search_enabled', return_value=True), \
                mock.patch('library.services.web_reader.BrowserSession', FakeBrowser):
            checked, _ = m._check_sources(None, [], 'A9F54220', 'SCHNEIDER ELECTRIC',
                                          {'website': 'se.com', 'search_url': ''}, class_name='BREAKER CIRCUIT')
        return checked, searched

    def test_stops_at_first_tier_with_a_valid_result(self):
        checked, searched = self.run_search({
            'site:se.com "A9F54220"': [('https://www.se.com/p/A9F54220', 'Schneider Electric A9F54220 MCB')],
        })
        self.assertEqual(searched, ['site:se.com "A9F54220"'])   # tiers 2 and 3 never searched
        self.assertEqual([(c['search_tier'], c['passed']) for c in checked], [(1, True)])

    def test_class_tier_only_after_manufacturer_tier_fails(self):
        checked, searched = self.run_search({
            '"A9F54220" BREAKER CIRCUIT': [('https://www.se.com/x/A9F54220', 'Schneider Electric A9F54220 breaker')],
        })
        self.assertEqual(searched, ['site:se.com "A9F54220"', 'SCHNEIDER ELECTRIC "A9F54220"',
                                    '"A9F54220" BREAKER CIRCUIT'])
        self.assertEqual([(c['search_tier'], c['passed']) for c in checked], [(2, True)])

    def test_part_number_only_last_and_similar_numbers_rejected(self):
        checked, searched = self.run_search({
            # tier 2 only shows a longer, different part number: never accepted
            '"A9F54220" BREAKER CIRCUIT': [('https://shop.example/A9F542201', 'Schneider Electric A9F542201')],
            '"A9F54220"': [('https://www.se.com/y/A9F54220', 'Schneider Electric A9F54220')],
        })
        self.assertEqual(searched[-1], '"A9F54220"')
        self.assertEqual([(c['search_tier'], c['passed']) for c in checked], [(3, True)])

    def test_claude_prompt_has_search_order(self):
        text = m._claude_search_order({'mpn': 'A9F54220', 'manufacturer_name': 'SCHNEIDER ELECTRIC',
                                       'website': 'se.com', 'class_name': 'BREAKER CIRCUIT'})
        self.assertLess(text.index('site:se.com "A9F54220"'), text.index('"A9F54220" BREAKER CIRCUIT'))
        self.assertLess(text.index('Step 2'), text.index('Step 3 - Part number only: "A9F54220"'))
