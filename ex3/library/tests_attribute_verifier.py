"""Tests for library/services/attribute_verifier.py (Attributes "Verify" column). No network, no database."""
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from library.services import attribute_verifier as av

PAGE = ('Schneider Electric Acti9 iC60H 2P 20A C Miniature Circuit-Breaker A9F54220. '
        'Number of poles: 2P. Rated current: 20 A. Breaking capacity 10 kA. Curve code C.')


class FindValueTests(SimpleTestCase):
    def test_phrase_with_separator_differences(self):
        found, snippet = av.find_value(PAGE, 'MINIATURE CIRCUIT BREAKER', '', 'TYPE')
        self.assertTrue(found)
        self.assertIn('Miniature Circuit-Breaker', snippet)

    def test_abbreviation_is_also_accepted(self):
        self.assertTrue(av.find_value(PAGE, 'MOULDED CASE CIRCUIT BREAKER', 'iC60H', 'TYPE')[0])

    def test_missing_value(self):
        self.assertFalse(av.find_value(PAGE, 'MOULDED CASE CIRCUIT BREAKER', 'MCCB', 'TYPE')[0])

    def test_no_partial_word_match(self):
        self.assertFalse(av.find_value('Model ABC123 only', 'ABC12', '', 'MODEL')[0])

    def test_weak_value_needs_attribute_name_nearby(self):
        self.assertTrue(av.find_value(PAGE, '20 A', '', 'RATED CURRENT')[0])
        self.assertFalse(av.find_value(PAGE, '20 A', '', 'FRAME SIZE')[0])

    def test_empty_page(self):
        self.assertEqual(av.find_value('', 'X', '', 'Y'), (False, ''))


class VerifyRowsTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def run_rows(self, rows, pages, mfr_urls=()):
        def fetch(url):
            text = pages.get(url, '')
            return {'text': text, 'error': '' if text else 'HTTP 404'}
        with mock.patch.object(av, 'manufacturer_source_urls', return_value=list(mfr_urls)), \
                mock.patch.object(av.mpn_verifier, 'fetch_page', side_effect=fetch), \
                mock.patch('library.services.web_reader.available', return_value=False):
            return av.verify_rows(rows, [])

    def test_row_url_is_checked(self):
        rows = [{'key': 1, 'attribute_name': 'TYPE', 'value': 'MINIATURE CIRCUIT BREAKER', 'url': 'https://a.example/p'},
                {'key': 2, 'attribute_name': 'TYPE', 'value': 'CONTACTOR', 'url': 'https://a.example/p'}]
        out = self.run_rows(rows, {'https://a.example/p': PAGE})
        self.assertEqual([r['valid'] for r in out], [True, False])
        self.assertEqual([r['checked'] for r in out], [True, True])   # second row: mismatched
        self.assertEqual(out[0]['source_url'], 'https://a.example/p')

    def test_unreadable_url_is_invalid(self):
        out = self.run_rows([{'key': 1, 'attribute_name': 'TYPE', 'value': 'X', 'url': 'https://gone.example/'}], {})
        self.assertFalse(out[0]['valid'])
        self.assertFalse(out[0]['checked'])   # needs to be verified, not mismatched
        self.assertIn('could not be read', out[0]['reason'])

    def test_falls_back_to_manufacturer_sources(self):
        rows = [{'key': 1, 'attribute_name': 'TYPE', 'value': 'MINIATURE CIRCUIT BREAKER', 'url': ''}]
        out = self.run_rows(rows, {'https://se.example/x': PAGE}, [('https://se.example/x', 'A9F54220')])
        self.assertTrue(out[0]['valid'])
        self.assertIn('A9F54220', out[0]['reason'])

    def test_no_source_is_invalid(self):
        out = self.run_rows([{'key': 1, 'attribute_name': 'TYPE', 'value': 'X', 'url': ''}], {})
        self.assertFalse(out[0]['valid'])
        self.assertFalse(out[0]['checked'])
        self.assertIn('No source', out[0]['reason'])

    def test_page_text_is_cached(self):
        rows = [{'key': 1, 'attribute_name': 'TYPE', 'value': 'MINIATURE CIRCUIT BREAKER', 'url': 'https://a.example/p'}]
        self.run_rows(rows, {'https://a.example/p': PAGE})
        out = self.run_rows(rows, {})   # second call: page served from the cache
        self.assertTrue(out[0]['valid'])
