"""
Headless browser (Playwright + Chromium) for part number verification.

- search_web(query): plain web search (Bing results page) for the part number exactly as stored,
  e.g. "62062ZC3"; returns result links in rank order.
- BrowserSession.read(url): opens a page like a real browser (runs JavaScript), so manufacturer
  sites that build their pages in the browser (SKF, ...) can be read.

Setup once on the server:  pip install playwright  &&  python -m playwright install chromium
If Playwright is not installed, available() is False and the verifier works without it.

Safety: every request the browser makes (pages, scripts, redirects) is checked against
_is_public_url, so a page cannot make the server reach internal network addresses.
Images, fonts and media are not downloaded (faster, less traffic).
"""
import logging
import re
import threading
import time
from urllib.parse import quote_plus, urlparse

from django.conf import settings

logger = logging.getLogger(__name__)

USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/130.0 Safari/537.36')
NAV_TIMEOUT_MS = 30000
SETTLE_TIMEOUT_MS = 8000
SEARCH_URL = 'https://www.bing.com/search?q={q}&setlang=en'
SEARCH_MIN_INTERVAL = 4.0     # seconds between searches (process-wide): stay a polite, low-volume client
BLOCKED_RESOURCES = {'image', 'font', 'media'}

_search_lock = threading.Lock()
_last_search = [0.0]


def available():
    if not getattr(settings, 'MPN_BROWSER', True):
        return False
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def search_enabled():
    return available() and bool(getattr(settings, 'MPN_WEB_SEARCH', True))


class BrowserSession:
    """One Chromium for one verification run. Use as a context manager."""

    def __init__(self):
        self._pw = None
        self._browser = None
        self._context = None
        self._host_ok = {}

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._context = self._browser.new_context(user_agent=USER_AGENT, locale='en-US', accept_downloads=False)
        self._context.route('**/*', self._guard)
        return self

    def __exit__(self, *exc):
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass

    def _public(self, url):
        from library.services.mpn_verifier import _is_public_url
        host = urlparse(url).hostname or ''
        if host not in self._host_ok:
            self._host_ok[host] = _is_public_url(url)
        return self._host_ok[host]

    def _guard(self, route):
        req = route.request
        if req.resource_type in BLOCKED_RESOURCES or not req.url.startswith(('http://', 'https://')) \
                or not self._public(req.url):
            return route.abort()
        return route.continue_()

    def _open(self, url):
        page = self._context.new_page()
        resp = page.goto(url, wait_until='domcontentloaded', timeout=NAV_TIMEOUT_MS)
        try:
            page.wait_for_load_state('networkidle', timeout=SETTLE_TIMEOUT_MS)
        except Exception:  # noqa: BLE001 - busy pages never go idle; use what has rendered
            pass
        return page, resp

    def read(self, url):
        """Same result shape as mpn_verifier.fetch_page."""
        result = {'requested_url': url, 'final_url': url, 'http_status': None, 'content_type': '',
                  'text': '', 'error': '', 'title': '', 'via': 'browser'}
        page = None
        try:
            page, resp = self._open(url)
            result['final_url'] = page.url
            result['http_status'] = resp.status if resp else None
            result['content_type'] = ((resp.headers.get('content-type') if resp else '') or '').lower()
            result['title'] = page.title() or ''
            result['text'] = re.sub(r'\s+', ' ', page.inner_text('body') or '').strip()
            if result['http_status'] and result['http_status'] >= 400:
                result['error'] = f"HTTP {result['http_status']}"
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            # PDFs start a download in Chromium: the caller reads them without the browser
            result['error'] = 'PDF/download' if 'download' in message.lower() else f'Browser: {exc.__class__.__name__}'
        finally:
            if page:
                try:
                    page.close()
                except Exception:  # noqa: BLE001
                    pass
        return result

    def links(self, url, limit=300):
        """Links of a page (e.g. a manufacturer's product search results): [{'url', 'title'}], http(s) only."""
        page = None
        try:
            page, _ = self._open(url)
            items = page.eval_on_selector_all(
                'a[href]', 'els => els.map(a => ({url: a.href, title: (a.innerText || a.title || "").trim()}))')
            out, seen = [], set()
            for item in items:
                link = (item.get('url') or '').split('#')[0]
                if link.startswith(('http://', 'https://')) and link not in seen:
                    seen.add(link)
                    out.append({'url': link, 'title': re.sub(r'\s+', ' ', item.get('title') or '')[:300]})
            return out[:limit]
        except Exception as exc:  # noqa: BLE001 - a broken search page must not stop verification
            logger.warning('Manufacturer search page failed: %s', exc.__class__.__name__)
            return []
        finally:
            if page:
                try:
                    page.close()
                except Exception:  # noqa: BLE001
                    pass

    def search(self, query, max_results=6):
        """Plain web search; returns [{'url', 'title'}] in rank order (links resolve when opened)."""
        with _search_lock:
            wait = _last_search[0] + SEARCH_MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last_search[0] = time.monotonic()
        page = None
        try:
            page, _ = self._open(SEARCH_URL.format(q=quote_plus(query)))
            body = page.inner_text('body') or ''
            if re.search(r'captcha|unusual traffic|verify you are a human', body, re.I):
                logger.warning('Web search asked for a CAPTCHA; skipping search')
                return []
            links = page.eval_on_selector_all(
                'li.b_algo',
                'els => els.map(e => { const a = e.querySelector("h2 a");'
                ' return {url: a ? a.href : "", title: a ? a.innerText : "", card: e.innerText}; })')
            return [l for l in links if l.get('url', '').startswith('http')][:max_results]
        except Exception as exc:  # noqa: BLE001
            logger.warning('Web search failed: %s', exc.__class__.__name__)
            return []
        finally:
            if page:
                try:
                    page.close()
                except Exception:  # noqa: BLE001
                    pass
