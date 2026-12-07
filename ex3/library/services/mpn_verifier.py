"""
Manufacturer Part Number (MPN) verification for Item Master 2.

Flow for one manufacturer + part number:
  1. Cache: an unexpired MpnVerification row is returned without calling Gemini.
  2. Gemini (REST, Google Search grounding, temperature 0) identifies the product and returns
     candidate source URLs and attribute values as JSON. ONE call per part number (free tier).
  3. Evidence check (decides the status, not the AI): every candidate URL is fetched by this server;
     a source counts only if its page text contains the exact part number and the manufacturer name.
     An attribute value counts only if it appears on a source page that passed that check.
  4. The result and a history row are stored.

Template mapping (map_attributes) is done per request: the extracted attribute names are matched to the
template's mandatory attributes and the values to existing ValueMaster rows (ItemMasterAttribute.value is a
foreign key, so text with no ValueMaster match is returned as a suggestion and never auto-filled).

Free-tier protection: a process-wide rate limiter (GEMINI_RPM), a daily budget counted from the history
table (GEMINI_DAILY_LIMIT), long cache (MPN_VERIFY_CACHE_DAYS), no retry loops on HTTP 429.
"""
import io
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from html import unescape
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone
from rapidfuzz import fuzz

from library.models import (
    ClassificationMaster, ClassificationValueAttribute, DataSourceMaster, ItemMasterAttribute, ItemSource,
    ManufacturerDetails, MpnVerification, MpnVerificationHistory, ValueMaster, normalize,
)

logger = logging.getLogger(__name__)

GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
GEMINI_TIMEOUT = 90           # seconds; grounded answers can take a while
FETCH_TIMEOUT = 10            # seconds per page
FETCH_MAX_BYTES = 5 * 1024 * 1024
FETCH_MAX_URLS = 8
FETCH_MAX_REDIRECTS = 5
BROWSER_MAX_PAGES = 6       # pages opened in the headless browser per part number
FETCH_HEADERS = {
    # Generic client name; no user or company details are sent to external sites.
    'User-Agent': 'Mozilla/5.0 (compatible; PartNumberVerifier/1.0)',
    'Accept': 'text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.8',
}
FAILED_CACHE_HOURS = 24       # API errors / quota: retry after a day, not after MPN_VERIFY_CACHE_DAYS

OFFICIAL_TYPES = ('MANUFACTURER', 'DATASHEET')
DATA_SOURCE_NAMES = {
    'MANUFACTURER': 'Manufacturer Website',
    'DATASHEET': 'Manufacturer Datasheet',
    'DISTRIBUTOR': 'Third Party Website',   # renamed from 'Distributor Website' (migration 0008)
}
# Same placeholder list as Item Master 2 / library/report.py: never fill these.
PLACEHOLDERS = {'---', 'NA', 'N/A', 'TBD', '.', '0', 'NIL', 'UNKNOWN', 'NOT FOUND', 'NOT AVAILABLE'}

# Short-lived statuses that are returned but never stored as a cache entry
QUOTA_EXCEEDED = 'QUOTA_EXCEEDED'

_rate_lock = threading.Lock()
_last_call = [0.0]


class GeminiQuotaError(Exception):
    pass


class GeminiError(Exception):
    pass


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def ai_engine():
    """MPN_AI_ENGINE: gemini (default) | ollama (free local model, reads the confirmed pages) | none."""
    return str(getattr(settings, 'MPN_AI_ENGINE', 'gemini') or 'gemini').strip().lower()


def ollama_enabled():
    return ai_engine() == 'ollama'


def claude_enabled():
    """Claude (Anthropic API, paid) with its own web search: MPN_AI_ENGINE=claude and ANTHROPIC_API_KEY set."""
    return ai_engine() == 'claude' and bool(getattr(settings, 'ANTHROPIC_API_KEY', ''))


def claude_budget_left():
    """Cost guard: Claude calls allowed today (CLAUDE_DAILY_LIMIT), counted from the history table."""
    return max(0, int(getattr(settings, 'CLAUDE_DAILY_LIMIT', 300)) - calls_today())


def gemini_enabled():
    """Gemini is used only when MPN_USE_GEMINI=True and a key is set (default: off, web search only)."""
    return ai_engine() == 'gemini' and bool(getattr(settings, 'MPN_USE_GEMINI', False)) \
        and bool(getattr(settings, 'GEMINI_API_KEY', ''))


def is_enabled():
    """Verification works with Gemini, or with the headless-browser web search alone (no API key)."""
    from library.services import web_reader
    if ai_engine() == 'claude':
        return claude_enabled()         # Claude only: no other search technique is used
    return gemini_enabled() or claude_enabled() or web_reader.search_enabled()


def fill_attributes_enabled():
    """MPN_FILL_ATTRIBUTES=False (default): part number validation only."""
    return bool(getattr(settings, 'MPN_FILL_ATTRIBUTES', False))


def normalize_mpn(mpn):
    """Identity key for the cache: letters and digits only, upper case."""
    return re.sub(r'[^A-Za-z0-9]', '', mpn or '').upper()[:40]


def _alnum(text):
    return re.sub(r'[^a-z0-9]', '', (text or '').lower())


def mpn_pattern(mpn):
    """
    Regex that finds the part number in page text, allowing the usual separator differences
    (6206-2Z/C3 = 6206 2Z C3) but not a longer/different part (6206-2Z must not match 6206-2ZC3,
    6206-2Z/C3 or 16206-2Z).
    """
    chars = [c for c in (mpn or '') if c.isalnum()]
    if not chars:
        return None
    body = r'[\s\-/._]*'.join(re.escape(c) for c in chars)
    return re.compile(
        r'(?<![A-Za-z0-9])(?<![A-Za-z0-9][\-/])' + body + r'(?![\-/]?[A-Za-z0-9])',
        re.IGNORECASE,
    )


def _manufacturer_tokens(name):
    """Words of the manufacturer name that identify it (drops legal suffixes and very short words)."""
    stop = {'inc', 'ltd', 'llc', 'gmbh', 'co', 'corp', 'corporation', 'company', 'limited', 'ag', 'sa', 'plc',
            'the', 'and', 'of', 'group', 'international', 'industries', 'bv', 'spa', 'srl', 'pvt', 'private'}
    words = re.findall(r'[A-Za-z0-9]+', name or '')
    return [w.lower() for w in words if w.lower() not in stop and len(w) >= 2]


def _manufacturer_on_page(name, text):
    tokens = _manufacturer_tokens(name)
    if not tokens or not text:
        return False
    if _alnum(name) and _alnum(name) in _alnum(text):
        return True
    # first identifying word as a whole word (e.g. "SKF" from "SKF GmbH")
    return re.search(r'(?<![A-Za-z0-9])' + re.escape(tokens[0]) + r'(?![A-Za-z0-9])', text, re.IGNORECASE) is not None


def _is_official_domain(url, manufacturer_name, website=''):
    host = (urlparse(url).hostname or '').lower()
    site = (website or '').strip().lower()
    if site and (host == site or host.endswith('.' + site)):
        return True      # the manufacturer's own website, as entered in Manufacturer Details
    host_alnum = _alnum(host)
    tokens = _manufacturer_tokens(manufacturer_name)
    if not tokens:
        return False
    if len(tokens[0]) >= 3 and tokens[0] in host_alnum:
        return True
    return _alnum(manufacturer_name) in host_alnum if len(_alnum(manufacturer_name)) >= 4 else False


def _is_public_url(url):
    """Only http(s) URLs whose host resolves to public addresses (no internal network access)."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            return False
        for info in socket.getaddrinfo(parsed.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                    or ip.is_multicast or ip.is_unspecified):
                return False
        return True
    except (ValueError, OSError):
        return False


def _html_to_text(html):
    html = re.sub(r'(?is)<(script|style|noscript)[^>]*>.*?</\1>', ' ', html)
    html = re.sub(r'(?s)<[^>]+>', ' ', html)
    return re.sub(r'\s+', ' ', unescape(html)).strip()


def _pdf_to_text(data):
    try:
        from pypdf import PdfReader   # optional dependency: pip install pypdf
    except ImportError:
        return None
    try:
        reader = PdfReader(io.BytesIO(data))
        return ' '.join((page.extract_text() or '') for page in reader.pages[:30])
    except Exception:  # noqa: BLE001 - a broken PDF is just "not readable"
        return None


def site_of(url):
    """Website identity for counting independent sources: store.psgdover.com -> psgdover.com."""
    host = (urlparse(url or '').hostname or '').lower()
    parts = host.split('.')
    return '.'.join(parts[-2:]) if len(parts) >= 2 else host


def distributor_sites(checked):
    """Different non-manufacturer websites that show the exact part number + manufacturer."""
    return sorted({site_of(c['url']) for c in checked
                   if c.get('passed') and c.get('source_type') not in OFFICIAL_TYPES})


def min_distributor_sites():
    return max(1, int(getattr(settings, 'MPN_MIN_DISTRIBUTOR_SITES', 3)))


def _same_url(a, b):
    return (a or '').rstrip('/').lower() == (b or '').rstrip('/').lower()


# ---------------------------------------------------------------------------
# page fetching (evidence)
# ---------------------------------------------------------------------------

def fetch_page(url):
    """
    Fetch a URL (following redirects manually so every hop is checked) and return
    {requested_url, final_url, http_status, content_type, text, error}.
    """
    result = {'requested_url': url, 'final_url': url, 'http_status': None, 'content_type': '', 'text': '', 'error': ''}
    current = url
    try:
        for _ in range(FETCH_MAX_REDIRECTS + 1):
            if not _is_public_url(current):
                result['error'] = 'URL not allowed'
                return result
            resp = requests.get(current, headers=FETCH_HEADERS, timeout=FETCH_TIMEOUT,
                                allow_redirects=False, stream=True)
            if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get('Location')
                resp.close()
                if not location:
                    break
                current = urljoin(current, location)
                continue
            result['final_url'] = current
            result['http_status'] = resp.status_code
            result['content_type'] = resp.headers.get('Content-Type', '').lower()
            if resp.status_code != 200:
                result['error'] = f'HTTP {resp.status_code}'
                resp.close()
                return result
            data = b''
            for chunk in resp.iter_content(64 * 1024):
                data += chunk
                if len(data) > FETCH_MAX_BYTES:
                    break
            resp.close()
            is_pdf = 'pdf' in result['content_type'] or data[:5] == b'%PDF-'
            if is_pdf:
                text = _pdf_to_text(data)
                if text is None:
                    result['error'] = 'PDF could not be read (install pypdf to check PDF datasheets)'
                    return result
                result['text'] = text
            else:
                encoding = resp.encoding or 'utf-8'
                result['text'] = _html_to_text(data.decode(encoding, errors='replace'))
            return result
        result['error'] = 'Too many redirects'
    except requests.RequestException as exc:
        result['error'] = f'Fetch failed: {exc.__class__.__name__}'
    return result


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

def _throttle():
    """Process-wide spacing between Gemini calls (free tier requests-per-minute)."""
    interval = 60.0 / max(1, int(getattr(settings, 'GEMINI_RPM', 8)))
    with _rate_lock:
        wait = _last_call[0] + interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.monotonic()


def calls_today():
    today = timezone.now().date()
    return MpnVerificationHistory.objects.filter(gemini_called=True, created_date__date=today).count()


def budget_left():
    return max(0, int(getattr(settings, 'GEMINI_DAILY_LIMIT', 200)) - calls_today())


def _retry_delay_seconds(error_json):
    try:
        for detail in error_json.get('error', {}).get('details', []):
            delay = detail.get('retryDelay')
            if delay:
                return float(str(delay).rstrip('s'))
    except (AttributeError, ValueError):
        pass
    return None


def build_prompt(ctx, search=True):
    if not fill_attributes_enabled():
        return build_prompt_part_only(ctx, search)
    mandatory = ', '.join(ctx['mandatory_attributes']) or '(none listed)'
    modifiers = ' / '.join(m for m in (ctx.get('modifier1'), ctx.get('modifier2'), ctx.get('modifier3')) if m and m != '--')
    return f"""You verify industrial spare-part numbers for a material master data team.
{"Use Google Search." if search else "You cannot browse: only give page URLs you are confident exist (prefer the manufacturer's own product page or datasheet). Every URL will be opened and checked; wrong URLs are discarded."}
Do not guess. Do not invent URLs, products or specifications.

Manufacturer name: {ctx['manufacturer_name']}
Manufacturer number (internal code): {ctx['manufacturer_code']}
Manufacturer part number (MPN): {ctx['mpn']}
Material description: {ctx.get('short_desc') or ''}
Noun: {ctx.get('noun') or ''}
Modifiers: {modifiers}
Mandatory attributes for this material template: {mandatory}

Tasks:
1. Decide whether this exact MPN exists for this manufacturer. Similar part numbers (extra or missing suffix
   characters) are DIFFERENT parts: do not use them.
2. Identify the exact product.
3. Find the official manufacturer product page or manufacturer datasheet that shows this exact MPN.
   Use an authorized distributor page only if no manufacturer source exists.
4. From those sources only, extract values for the mandatory attributes listed above (and other key
   technical specifications). Every value must come from a source URL you list; copy units as written.
5. Report any mismatch between the product and the material description / noun / modifiers.

Answer with ONLY this JSON (no markdown, no comments):
{{
  "exists": true | false | null,
  "product_name": "",
  "product_category": "",
  "manufacturer_confirmed": true | false,
  "sources": [{{"url": "", "type": "MANUFACTURER | DATASHEET | DISTRIBUTOR", "title": ""}}],
  "attributes": [{{"name": "", "value": "", "source_url": ""}}],
  "mismatches": [""],
  "notes": ""
}}
If you cannot find reliable evidence, set "exists": null and leave "sources" and "attributes" empty."""


def build_prompt_part_only(ctx, search=True):
    """Part number validation only: no attribute extraction (shorter prompt, fewer tokens)."""
    modifiers = ' / '.join(m for m in (ctx.get('modifier1'), ctx.get('modifier2'), ctx.get('modifier3')) if m and m != '--')
    return f"""You verify industrial spare-part numbers for a material master data team.
{"Use Google Search." if search else "You cannot browse: only give page URLs you are confident exist (prefer the manufacturer's own product page or datasheet). Every URL will be opened and checked; wrong URLs are discarded."}
Do not guess. Do not invent URLs or products.

Manufacturer name: {ctx['manufacturer_name']}
Manufacturer number (internal code): {ctx['manufacturer_code']}
Manufacturer part number (MPN): {ctx['mpn']}
Material description: {ctx.get('short_desc') or ''}
Noun: {ctx.get('noun') or ''}
Modifiers: {modifiers}

Tasks:
1. Decide whether this exact MPN exists for this manufacturer. Similar part numbers (extra or missing suffix
   characters) are DIFFERENT parts: do not use them.
2. Identify the exact product.
3. Give the official manufacturer product page or manufacturer datasheet that shows this exact MPN.
   Use an authorized distributor page only if no manufacturer source exists.
4. Report any mismatch between the product and the material description / noun / modifiers.

Answer with ONLY this JSON (no markdown, no comments):
{{
  "exists": true | false | null,
  "product_name": "",
  "product_category": "",
  "manufacturer_confirmed": true | false,
  "sources": [{{"url": "", "type": "MANUFACTURER | DATASHEET | DISTRIBUTOR", "title": ""}}],
  "mismatches": [""],
  "notes": ""
}}
If you cannot find reliable evidence, set "exists": null and leave "sources" empty."""


EXTRACT_MAX_PAGES = 3          # local model: only the best confirmed pages
EXTRACT_WINDOW = 1500          # characters kept around each part number hit
EXTRACT_MAX_CHARS = 6000       # page text sent to the local model in total


def _excerpt(text, pattern, window=EXTRACT_WINDOW, limit=EXTRACT_MAX_CHARS):
    """The parts of a page around the part number (merged windows), at most `limit` characters."""
    text = text or ''
    spans = []
    for m in (pattern.finditer(text) if pattern else []):
        start, end = max(0, m.start() - window), min(len(text), m.end() + window)
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    if not spans:
        return text[:limit]
    return ' … '.join(text[a:b] for a, b in spans)[:limit]


def build_extract_prompt(ctx, checked, texts):
    """
    Prompt for the local model: read ONLY the given page excerpts (already confirmed to show the part
    number and the manufacturer) and copy facts from them. It cannot browse and is never asked whether
    the part exists.
    """
    pattern = mpn_pattern(ctx['mpn'])
    passed = [c for c in checked if c['passed']]
    passed.sort(key=lambda c: c['source_type'] not in OFFICIAL_TYPES)   # official pages first
    pages = passed[:EXTRACT_MAX_PAGES]
    budget = EXTRACT_MAX_CHARS // max(1, len(pages))
    blocks = []
    for i, c in enumerate(pages, 1):
        body = _excerpt(texts.get(c['url']) or texts.get(c['requested_url']) or '', pattern, limit=budget)
        blocks.append(f'SOURCE {i}\nURL: {c["url"]}\nTITLE: {c.get("title") or ""}\nTEXT: {body}')
    modifiers = ' / '.join(m for m in (ctx.get('modifier1'), ctx.get('modifier2'), ctx.get('modifier3')) if m and m != '--')
    if fill_attributes_enabled():
        wanted = ', '.join(ctx['mandatory_attributes']) or '(none listed)'
        attr_task = (f'3. Copy the values of these attributes if the text states them: {wanted} '
                     '(and other key technical specifications). Copy each value and unit exactly as written.')
    else:
        attr_task = '3. Leave "attributes" empty.'
    return f"""You read product web pages for a material master data team. Use ONLY the source text below.
Do not use your own knowledge. Do not guess. If something is not written in the text, leave it out.

Manufacturer: {ctx['manufacturer_name']}
Manufacturer part number (MPN): {ctx['mpn']}
Material description: {ctx.get('short_desc') or ''}
Noun: {ctx.get('noun') or ''}
Modifiers: {modifiers}

{chr(10).join(blocks)}

Tasks:
1. product_name: the product name for this exact MPN as written in the text.
2. product_category: the product type as written in the text.
{attr_task}
4. mismatches: list clear contradictions between the product in the text and the material description /
   noun / modifiers (e.g. text says "ball valve", description says "gate valve"). Empty if none.
Every attribute needs "source_url" = the URL of the SOURCE it was copied from.

Answer with ONLY this JSON:
{{"product_name": "", "product_category": "", "attributes": [{{"name": "", "value": "", "source_url": ""}}], "mismatches": []}}"""


def _parse_json(text):
    """Lenient JSON parsing: code fences, text around the object."""
    if not text:
        return None
    cleaned = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.IGNORECASE | re.MULTILINE)
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    start, end = cleaned.find('{'), cleaned.rfind('}')
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start:end + 1])
        except ValueError:
            return None
    return None


def _search_blocked_key():
    return f'gemini_search_blocked_{timezone.now().date().isoformat()}'


def use_search():
    """
    GEMINI_USE_SEARCH: 'on' = always Google Search grounding, 'off' = never,
    'auto' (default) = Search unless it was refused (HTTP 429) earlier today.
    Free keys usually have no Search quota; billing turns it on.
    """
    mode = str(getattr(settings, 'GEMINI_USE_SEARCH', 'auto')).lower()
    if mode == 'off':
        return False
    if mode == 'on':
        return True
    return not cache.get(_search_blocked_key())


def call_gemini(prompt, prompt_no_search=None):
    """
    One Gemini call. Returns (parsed_json_or_None, grounding_urls, raw_text, search_used).
    In 'auto' mode a 429 on the Search call switches to a plain call (and remembers it for the day).
    Raises GeminiQuotaError on 429 (after at most one short retry) and GeminiError otherwise.
    """
    url = GEMINI_URL.format(model=settings.GEMINI_MODEL)
    headers = {'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'}
    search = use_search()
    auto = str(getattr(settings, 'GEMINI_USE_SEARCH', 'auto')).lower() == 'auto'

    def make_body():
        body = {
            'contents': [{'role': 'user', 'parts': [{'text': prompt if search else (prompt_no_search or prompt)}]}],
            'generationConfig': {'temperature': 0},
        }
        if search:
            body['tools'] = [{'google_search': {}}]
        return body

    body = make_body()
    retried_429 = False
    attempts_5xx = 0
    while True:
        _throttle()
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=GEMINI_TIMEOUT)
        except requests.RequestException as exc:
            attempts_5xx += 1
            if attempts_5xx <= 2:
                time.sleep(2 ** attempts_5xx)
                continue
            raise GeminiError(f'Gemini not reachable: {exc.__class__.__name__}')

        if resp.status_code == 429:
            try:
                err = resp.json()
            except ValueError:
                err = {}
            message = str(err.get('error', {}).get('message', ''))
            if search and auto:
                # Search grounding refused (no quota on this key): continue without Search today
                logger.warning('Gemini Search grounding refused (429); using plain Gemini for today')
                cache.set(_search_blocked_key(), True, 24 * 3600)
                search = False
                body = make_body()
                continue
            delay = _retry_delay_seconds(err)
            per_day = 'perday' in message.replace(' ', '').lower()
            if not retried_429 and not per_day and delay is not None and delay <= 30:
                retried_429 = True
                time.sleep(delay)
                continue
            raise GeminiQuotaError(message or 'Gemini quota exceeded')

        if resp.status_code >= 500:
            attempts_5xx += 1
            if attempts_5xx <= 2:
                time.sleep(2 ** attempts_5xx)
                continue
            raise GeminiError(f'Gemini error HTTP {resp.status_code}')

        if resp.status_code != 200:
            try:
                message = resp.json().get('error', {}).get('message', '')
            except ValueError:
                message = ''
            # never echo the request (it carries the key header); only Google's message
            raise GeminiError(f'Gemini error HTTP {resp.status_code}: {message[:200]}')

        data = resp.json()
        candidate = (data.get('candidates') or [{}])[0]
        parts = (candidate.get('content') or {}).get('parts') or []
        raw_text = ''.join(p.get('text', '') for p in parts)
        grounding = []
        for chunk in (candidate.get('groundingMetadata') or {}).get('groundingChunks') or []:
            web = chunk.get('web') or {}
            if web.get('uri'):
                grounding.append({'url': web['uri'], 'title': web.get('title', '')})
        return _parse_json(raw_text), grounding, raw_text, search


# ---------------------------------------------------------------------------
# verification
# ---------------------------------------------------------------------------

def _evidence_snippet(text, pattern, width=160):
    m = pattern.search(text or '') if pattern else None
    if not m:
        return ''
    start, end = max(0, m.start() - width), min(len(text), m.end() + width)
    return ('…' if start else '') + text[start:end].strip() + ('…' if end < len(text) else '')


def _gemini_candidates(ai, grounding):
    candidates = []
    for src in (ai or {}).get('sources') or []:
        if isinstance(src, dict) and src.get('url'):
            candidates.append({'url': src['url'], 'ai_type': str(src.get('type', '')).upper(), 'title': src.get('title', '')})
    for attr in (ai or {}).get('attributes') or []:
        if isinstance(attr, dict) and attr.get('source_url'):
            candidates.append({'url': attr['source_url'], 'ai_type': '', 'title': ''})
    for g in grounding:
        candidates.append({'url': g['url'], 'ai_type': '', 'title': g.get('title', '')})
    unique, seen = [], set()
    for c in candidates:
        key = c['url'].rstrip('/').lower()
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique[:FETCH_MAX_URLS]


def _evaluate(cand, page, pattern, manufacturer_name, origin, website=''):
    """What was actually found on one page."""
    text = page['text']
    mpn_found = bool(pattern and text and pattern.search(text))
    final_url = page['final_url']
    # a page on the website entered for this manufacturer (Manufacturer Details) confirms the manufacturer,
    # e.g. "MERLIN GERIN (SCHNEIDER ELECTRIC)" parts on se.com, where pages only say "Schneider Electric"
    on_own_site = bool(website) and bool(text) and _is_official_domain(final_url, '', website)
    mfr_found = on_own_site or _manufacturer_on_page(manufacturer_name, text)
    if _is_official_domain(final_url, manufacturer_name, website):
        source_type = 'DATASHEET' if ('pdf' in page['content_type'] or final_url.lower().endswith('.pdf')) else 'MANUFACTURER'
    else:
        source_type = 'DISTRIBUTOR'
    return {
        'requested_url': cand['url'],
        'url': final_url,
        'title': page.get('title') or cand.get('title', ''),
        'ai_type': cand.get('ai_type', ''),
        'origin': origin,                       # gemini | manufacturer | search | claude | user
        'via': page.get('via', 'http'),         # http | browser
        'source_type': source_type,
        'http_status': page['http_status'],
        'mpn_found': mpn_found,
        'manufacturer_found': mfr_found,
        'passed': mpn_found and mfr_found,
        'error': page['error'],
        'snippet': _evidence_snippet(text, pattern) if mpn_found else '',
    }


def _check_sources(ai, grounding, mpn, manufacturer_name, site=None, class_name=''):
    """
    Open candidate pages and record what was actually found on each:
      1. Gemini's links, plain HTTP (fast, in parallel).
      2. Headless browser, if installed: the manufacturer's own product search page (Manufacturer Details
         "product search URL"), following only result links that show the part number; then Gemini's links
         that plain HTTP could not confirm (pages built by JavaScript); then web search in strict priority
         (_search_tiers): 1. Part number + Manufacturer, 2. Part number + Class, 3. Part number only.
         A tier is searched only when the ones before it found no valid result; everything stops at the first
         valid result (an official manufacturer page, or enough distributor sites: official_confirmed).
    Every page is tagged with the search tier that found it ('search_tier': 1-3; the manufacturer's own site
    and AI links are tier 1).
    site: {'website': 'skf.com', 'search_url': 'https://…?q={mpn}'} or None.
    """
    from library.services import web_reader

    site = site or {}
    website = site.get('website') or ''
    pattern = mpn_pattern(mpn)
    checked, texts = [], {}

    def add(entry, text, tier=1):
        entry.setdefault('search_tier', tier)
        checked.append(entry)
        texts[entry['url']] = text
        texts[entry['requested_url']] = text

    def official_confirmed():
        # stop opening pages once the part is confirmed: an official page, or enough different shops
        return any(c['passed'] and c['source_type'] in OFFICIAL_TYPES for c in checked)             or len(distributor_sites(checked)) >= min_distributor_sites()

    gemini_cands = _gemini_candidates(ai, grounding)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = list(pool.map(lambda c: fetch_page(c['url']), gemini_cands))
    retry = []
    for cand, page in zip(gemini_cands, pages):
        entry = _evaluate(cand, page, pattern, manufacturer_name, 'gemini', website)
        add(entry, page['text'])
        if not entry['passed'] and entry['error'] != 'URL not allowed':
            retry.append((cand, entry))

    if official_confirmed() or not web_reader.available():
        return checked, texts

    try:
        with web_reader.BrowserSession() as browser:
            opened = 0
            # 0. the manufacturer's own site (Manufacturer Details "Product / Search URL", {mpn} = part number):
            #    - {mpn} in the page path (e.g. https://www.se.com/ae/en/product/{mpn}/) = the product page itself;
            #    - {mpn} in the query (e.g. …/search?q={mpn}) = a search page: only its result links that show
            #      the part number are opened; the search page never counts (it repeats the query even with
            #      no results). Error pages (HTTP 4xx/5xx) never count either.
            template = site.get('search_url') or ''
            if template and pattern:
                target = template.replace('{mpn}', quote(mpn.strip(), safe=''))
                if '{mpn}' in urlparse(template).path:
                    links = [{'url': target, 'title': ''}]
                else:
                    # result links only: never another search page (other language / filters repeat the query)
                    def is_result(link):
                        parts = urlparse(link['url'])
                        if 'search' in parts.path.lower() or pattern.search(unquote(parts.query)):
                            return False
                        return bool(pattern.search(f"{link.get('title', '')} {unquote(parts.path)}"))
                    links = [l for l in browser.links(target) if is_result(l)][:3]
                for link in links:
                    if opened >= BROWSER_MAX_PAGES or official_confirmed():
                        break
                    if any(_same_url(c['url'], link['url']) for c in checked):
                        continue
                    page = browser.read(link['url'])
                    opened += 1
                    if page['error'] == 'PDF/download':
                        page = fetch_page(link['url'])          # catalogue / datasheet PDF
                    if (page.get('http_status') or 0) >= 400:
                        page = {**page, 'text': ''}             # "not found" pages may repeat the part number
                    add(_evaluate({'url': link['url'], 'title': link.get('title', '')}, page, pattern,
                                  manufacturer_name, 'manufacturer', website), page['text'])
            # 1. Gemini first: its links that plain HTTP could not confirm (pages built by JavaScript)
            for cand, old in retry:
                if opened >= BROWSER_MAX_PAGES or official_confirmed():
                    break
                page = browser.read(cand['url'])
                opened += 1
                entry = _evaluate(cand, page, pattern, manufacturer_name, 'gemini', website)
                if entry['passed'] or (page['text'] and not old['passed']):
                    checked.remove(old)          # the browser's reading replaces the plain HTTP one
                    add(entry, page['text'])
            # 2. then web search in strict priority: Part number + Manufacturer, + Class, alone (_search_tiers)
            if web_reader.search_enabled():
                seen = set()
                tier_queries = [(t, q) for t, qs in _search_tiers(ai, mpn, manufacturer_name, website, class_name)
                                for q in qs]
                for tier, query in tier_queries:
                    if opened >= BROWSER_MAX_PAGES or official_confirmed():
                        break      # a valid result was found: lower-priority tiers are not searched
                    for result in browser.search(query, max_results=10):
                        if opened >= BROWSER_MAX_PAGES or official_confirmed():
                            break
                        if result['url'] in seen:
                            continue
                        seen.add(result['url'])
                        # open only results whose title/summary shows the part number (skips unrelated pages,
                        # e.g. when the search engine returns junk results to automated clients)
                        if not (pattern and pattern.search(f"{result.get('title', '')} {result.get('card', '')}")):
                            continue
                        page = browser.read(result['url'])
                        opened += 1
                        if (urlparse(page['final_url']).hostname or '').endswith('bing.com'):
                            continue    # the search engine's redirect did not reach the real page
                        if any(_same_url(c['url'], page['final_url']) for c in checked):
                            continue
                        cand = {'url': page['final_url'], 'title': result.get('title', '')}
                        add(_evaluate(cand, page, pattern, manufacturer_name, 'search', website), page['text'], tier)
    except Exception as exc:  # noqa: BLE001 - browser problems must not break verification
        logger.warning('Headless browser unavailable: %s', exc)
    return checked, texts


SEARCH_TIERS = {1: 'Part number + Manufacturer', 2: 'Part number + Class', 3: 'Part number only'}


def _search_tiers(ai, mpn, manufacturer_name, website='', class_name=''):
    """
    Web search in strict priority order: [(tier, [queries])]. The next tier is searched only when the
    previous one found no valid result (see _check_sources), and searching stops at the first valid result.
      1. Part number + Manufacturer: on the manufacturer's own website first (site:skf.com "62062ZC3"),
         then the AI identification of the part (e.g. "SKF 6206-2Z/C3 Deep groove ball bearing", when an AI
         is used), then manufacturer name + part number;
      2. Part number + Class (e.g. "A9F54220" BREAKER CIRCUIT);
      3. Part number only.
    Search words never decide anything: a page is valid only if it shows the exact part number and the
    manufacturer (_evaluate), so similar or approximate part numbers are never accepted.
    """
    def clean(text):
        return re.sub(r'[\s"]+', ' ', str(text or '')).strip()[:120]

    part = clean(mpn)
    tier1 = []
    if website:
        tier1.append(f'site:{clean(website)} "{part}"')
    product = clean((ai or {}).get('product_name')) if isinstance(ai, dict) else ''
    if product and (ai or {}).get('exists') is not False:
        tier1.append(product)
    mfr = clean(manufacturer_name)
    if mfr:
        tier1.append(f'{mfr} "{part}"')
    tier2 = [f'"{part}" {clean(class_name)}'] if clean(class_name) else []
    tier3 = [f'"{part}"']

    tiers, seen = [], set()
    for tier, queries in ((1, tier1), (2, tier2), (3, tier3)):
        queries = [q for q in dict.fromkeys(queries) if q.strip('" ') and q not in seen]
        seen.update(queries)
        if queries:
            tiers.append((tier, queries))
    return tiers


def _search_queries(ai, mpn, manufacturer_name, website='', class_name=''):
    """All search queries in priority order (flat list of _search_tiers)."""
    return [q for _, queries in _search_tiers(ai, mpn, manufacturer_name, website, class_name) for q in queries]


def _find_checked(checked, url):
    for c in checked:
        if _same_url(c['requested_url'], url) or _same_url(c['url'], url):
            return c
    return None


def _verify_attributes(ai, checked, texts):
    """Keep each AI value with its own evidence verdict."""
    official_passed = any(c['passed'] and c['source_type'] in OFFICIAL_TYPES for c in checked)
    out = []
    for attr in (ai or {}).get('attributes') or []:
        if not isinstance(attr, dict):
            continue
        name = str(attr.get('name') or '').strip()
        value = str(attr.get('value') or '').strip()
        if not name or not value or value.upper() in PLACEHOLDERS:
            continue
        src = _find_checked(checked, attr.get('source_url'))
        verified, reason = False, ''
        if not src:
            reason = 'No source URL given for this value'
        elif not src['passed']:
            reason = 'Source page does not show this part number'
        elif official_passed and src['source_type'] not in OFFICIAL_TYPES:
            reason = 'Distributor source ignored: a manufacturer source exists'
        elif _alnum(value) and _alnum(value) in _alnum(texts.get(src['url']) or texts.get(src['requested_url']) or ''):
            verified = True
        else:
            reason = 'Value not found on the source page'
        out.append({
            'name': name,
            'value': value,
            'source_url': src['url'] if src else (attr.get('source_url') or ''),
            'source_type': src['source_type'] if src else '',
            'verified': verified,
            'reason': reason,
        })
    return out


def _decide_status(ai, checked, specs, ai_grounded=False):
    passed = [c for c in checked if c['passed']]
    official = [c for c in passed if c['source_type'] in OFFICIAL_TYPES]
    any_mpn = any(c['mpn_found'] for c in checked)

    # same attribute, two different verified values -> sources disagree
    seen, conflict = {}, False
    for s in specs:
        if s['verified']:
            key = _alnum(s['name'])
            if key in seen and seen[key] != _alnum(s['value']):
                conflict = True
            seen.setdefault(key, _alnum(s['value']))

    mismatches = [m for m in (ai or {}).get('mismatches') or [] if isinstance(m, str) and m.strip()]
    # Invalid only when Gemini searched the web (grounded) and still found nothing: an answer from
    # memory alone is never enough to call a part number invalid (it was wrong for NTN 6206ZZC3).
    if ai_grounded and ai and ai.get('exists') is False and not any_mpn:
        return 'INVALID', f'{_ai_label()} reports this part number does not exist and no source shows it.'
    if passed and (conflict or mismatches):
        return 'REVIEW', 'Sources disagree or the product does not match the material description.'
    if official:
        return 'VERIFIED', 'Part number confirmed on an official manufacturer source.'
    sites = distributor_sites(checked)
    if len(sites) >= min_distributor_sites():
        return 'VERIFIED', (f'Part number confirmed on {len(sites)} different distributor websites '
                            f'({", ".join(sites[:5])}); the manufacturer site could not confirm it.')
    if passed:
        return 'PARTIAL', (f'Part number confirmed on {len(sites)} distributor website(s) only; '
                           f'{min_distributor_sites()} needed for Verified.')
    if any_mpn:
        return 'UNVERIFIED', 'Part number found, but the manufacturer could not be confirmed on the same page.'
    return 'UNVERIFIED', 'No reachable source page shows this part number.'


def _context(manufacturer, mpn, item_code, template):
    item = ItemSource.objects.filter(material_code=item_code).only('short_desc').first() if item_code else None
    mandatory = []
    if template and fill_attributes_enabled():
        mandatory = list(
            template.attributes.filter(mandatory=True).select_related('attribute')
            .order_by('sequence_number').values_list('attribute__attribute_value', flat=True)
        )
    from library.services.class_master import build_class_name

    noun = template.noun.noun_name if template and template.noun_id else ''
    mods = [template.modifier1.modifier_name if template and template.modifier1_id else '',
            template.modifier2.modifier_name if template and template.modifier2_id else '',
            template.modifier3.modifier_name if template and template.modifier3_id else '']
    return {
        'manufacturer_name': manufacturer.manufacturer_name,
        'manufacturer_code': manufacturer.manufacturer_code,
        'website': getattr(manufacturer, 'website', '') or '',
        'mpn': mpn,
        'short_desc': item.short_desc if item else '',
        'noun': noun,
        'modifier1': mods[0],
        'modifier2': mods[1],
        'modifier3': mods[2],
        # Class = Noun + Modifier 1-3 (same name as the Class dropdown), used by search priority 2
        'class_name': build_class_name(noun, *mods) if noun else '',
        'mandatory_attributes': mandatory,
    }


def verify(manufacturer, mpn, item_code=None, template=None, force=False, user_id=None):
    """
    Returns (MpnVerification or None, extra) where extra = {'cached': bool, 'status_override': str|None, 'message': str}.
    status_override is QUOTA_EXCEEDED when no call could be made (nothing is stored then).
    """
    key = normalize_mpn(mpn)
    record = MpnVerification.objects.filter(manufacturer=manufacturer, normalized_mpn=key).first()
    now = timezone.now()
    if record and not force and record.expires_at and record.expires_at > now:
        return record, {'cached': True, 'status_override': None, 'message': record.message}

    from library.services import web_reader
    use_gemini = gemini_enabled()
    use_claude = claude_enabled()
    claude_allowed = use_claude and claude_budget_left() > 0
    gemini_allowed = use_gemini and budget_left() > 0
    if use_gemini and not gemini_allowed and not web_reader.search_enabled():
        return record, {'cached': bool(record), 'status_override': QUOTA_EXCEEDED,
                        'message': 'Daily verification limit reached - retry tomorrow.'}
    if use_claude and not claude_allowed:
        return record, {'cached': bool(record), 'status_override': QUOTA_EXCEEDED,
                        'message': 'Daily Claude verification limit reached - retry tomorrow.'}

    ctx = _context(manufacturer, mpn, item_code, template)
    if record is None:
        record = MpnVerification(manufacturer=manufacturer, normalized_mpn=key, created_by=user_id)
    record.mpn = mpn
    record.modified_by = user_id
    record.model_used = settings.GEMINI_MODEL

    # gemini_called = "an AI web search was called" (Gemini or Claude); counted for the daily limits
    history = {'triggered_by': 'manual' if force else 'auto', 'gemini_called': gemini_allowed or claude_allowed,
               'raw_response': None,
               'sources_checked': [], 'error': ''}
    ai, grounding, ai_grounded = None, [], False
    claude_pages = []
    if use_claude:
        from library.services.claude_client import ClaudeQuotaError
        record.model_used = _claude_model()[:60]
        try:
            ai, grounding, claude_pages, ai_grounded = _claude_ask(ctx, history)
        except ClaudeQuotaError as exc:
            # rate / spending limit or no credit: Claude only, so nothing else is tried and nothing stored
            return (record if record.pk else None), {
                'cached': bool(record.pk), 'status_override': QUOTA_EXCEEDED, 'message': str(exc)[:300]}
    elif not use_gemini:
        record.model_used = 'web search'          # normal mode: plain web search for the part number
    elif not gemini_allowed:
        history['error'] = 'Gemini daily limit reached: web search only'
        record.model_used = 'web search only'
    else:
        try:
            ai, grounding, raw_text, search_used = call_gemini(build_prompt(ctx), build_prompt(ctx, search=False))
            ai_grounded = bool(search_used and grounding)
            if not search_used:
                record.model_used = f'{settings.GEMINI_MODEL} (no search)'[:60]
            history['raw_response'] = ai if ai is not None else {'unparsed_text': raw_text[:20000]}
            if ai is None:
                history['error'] = 'Gemini answer was not valid JSON'
        except GeminiQuotaError as exc:
            logger.warning('Gemini quota exceeded for %s %s: %s', manufacturer.pk, mpn, exc)
            if not web_reader.search_enabled():
                record_saved = record if record.pk else None
                if record_saved:
                    MpnVerificationHistory.objects.create(
                        verification=record_saved, status=QUOTA_EXCEEDED, created_by=user_id, error=str(exc)[:500],
                        **{k: v for k, v in history.items() if k != 'error'})
                return record_saved, {'cached': bool(record_saved), 'status_override': QUOTA_EXCEEDED,
                                      'message': 'Gemini free-tier limit reached - retry later.'}
            history['error'] = 'Gemini limit reached: web search only'
        except GeminiError as exc:
            logger.error('Gemini call failed for %s %s: %s', manufacturer.pk, mpn, exc)
            history['error'] = str(exc)[:500]

    site = {'website': getattr(manufacturer, 'website', '') or '',
            'search_url': getattr(manufacturer, 'product_search_url', '') or ''}
    if use_claude:
        checked, texts = _claude_evidence(mpn, manufacturer.manufacturer_name, site['website'],
                                          claude_pages, grounding)
    else:
        checked, texts = _check_sources(ai, grounding, mpn, manufacturer.manufacturer_name, site,
                                        class_name=ctx.get('class_name', ''))
    if ollama_enabled():
        ai = _ollama_read(ctx, checked, texts, history, record)
    specs = _verify_attributes(ai, checked, texts)
    status_value, message = _decide_status(ai, checked, specs, ai_grounded=ai_grounded)
    if history['error'] and status_value == 'UNVERIFIED':
        message = f"Verification could not complete: {history['error']}"

    best = next((c for c in checked if c['passed'] and c['source_type'] in OFFICIAL_TYPES), None) \
        or next((c for c in checked if c['passed']), None)

    record.status = status_value
    record.message = message[:500]
    record.product_name = (str((ai or {}).get('product_name') or '') or best.get('title', ''))[:255] if best else ''
    record.product_category = str((ai or {}).get('product_category') or '')[:255] if best else ''
    record.manufacturer_match = bool(best and best['manufacturer_found'])
    record.source_url = best['url'][:2000] if best else ''
    record.source_type = best['source_type'] if best else ''
    record.evidence_snippet = best['snippet'] if best else ''
    record.specs = specs
    record.sources = checked
    record.mismatch_notes = '; '.join(m for m in (ai or {}).get('mismatches') or [] if isinstance(m, str))[:2000]
    record.verified_at = now
    # API errors, quota, or nothing found by web search alone: retry after a day, not after the long cache
    failed_run = status_value == 'UNVERIFIED' and (bool(history['error']) or not use_gemini)
    record.expires_at = now + (timedelta(hours=FAILED_CACHE_HOURS) if failed_run
                               else timedelta(days=int(getattr(settings, 'MPN_VERIFY_CACHE_DAYS', 90))))
    record.save()

    history['sources_checked'] = checked
    MpnVerificationHistory.objects.create(verification=record, status=status_value, created_by=user_id, **history)
    return record, {'cached': False, 'status_override': None, 'message': record.message}


def _ai_label():
    return 'Claude' if ai_engine() == 'claude' else 'Gemini'


def _claude_model():
    from library.services.claude_client import model_name
    return model_name()


def _claude_search_order(ctx):
    """Search priority for Claude (same three tiers as _search_tiers for the server's own web search)."""
    mpn, mfr = ctx.get('mpn', ''), ctx.get('manufacturer_name', '')
    website = (ctx.get('website') or '').strip()
    class_name = (ctx.get('class_name') or '').strip()
    step1 = (f'on the manufacturer\'s own website first (site:{website} "{mpn}"), then "{mfr} {mpn}"'
             if website else f'"{mfr} {mpn}", preferring the manufacturer\'s own website')
    step2 = (f'"{mpn}" {class_name}' if class_name else f'"{mpn}" with the noun / modifiers given above')
    return (
        '\nSEARCH ORDER (follow strictly; go to the next step ONLY if the previous step found no page that shows '
        'this exact MPN for this manufacturer, and STOP searching as soon as one does):'
        f'\n  Step 1 - Part number + Manufacturer: {step1}.'
        f'\n  Step 2 - Part number + Class: {step2}.'
        f'\n  Step 3 - Part number only: "{mpn}".'
        '\nA page counts only if it shows exactly this MPN (not a similar number with extra or missing characters) '
        'and this manufacturer. Never use approximate matches.')


def _claude_ask(ctx, history):
    """
    Claude with its own web search (MPN_AI_ENGINE=claude): same prompt and JSON answer as Gemini.
    Returns (ai, sources it found, grounded). Errors go to the history; verification then continues
    with this server's own page checks, exactly as when Gemini fails.
    """
    from library.services.claude_client import ClaudeError, call_claude

    prompt = build_prompt(ctx).replace(
        'Use Google Search.', 'Use the web_search tool to find pages and web_fetch to read them.') + (
        '\n"mismatches" lists ONLY clear contradictions between the product and the material description / '
        'noun / modifiers given above (e.g. the product is a gate valve, the description says ball valve). '
        'Leave it empty when those fields are empty or nothing contradicts them; put other remarks in "notes".'
        '\nOpen every page you list in "sources" with web_fetch, so its text can be checked.'
        + _claude_search_order(ctx))
    from library.services.claude_client import ClaudeQuotaError
    try:
        result = call_claude(prompt)
    except ClaudeQuotaError:
        raise
    except ClaudeError as exc:
        logger.warning('Claude call failed for %s: %s', ctx['mpn'], exc)
        history['error'] = str(exc)[:500]
        return None, [], [], False
    ai, sources, pages, raw = result['ai'], result['sources'], result['pages'], result['raw']
    history['raw_response'] = ai if isinstance(ai, dict) else {'unparsed_text': (raw or '')[:20000]}
    if not isinstance(ai, dict):
        history['error'] = 'Claude answer was not valid JSON'
        return None, sources, pages, False
    return ai, sources, pages, bool(result['searches'] and sources)


CLAUDE_MAX_EVIDENCE = 30      # pages / search results recorded per part number


def _claude_evidence(mpn, manufacturer_name, website, pages, search_results):
    """
    Claude-only evidence (MPN_AI_ENGINE=claude): no page is downloaded by this server.
      1. pages Claude opened with web_fetch: their full text is checked;
      2. Claude's search results: their title and address are checked (pages Claude could not read as
         text, e.g. shops built with JavaScript, still count when the result itself shows the part).
    Same rule as everywhere: the exact part number AND the manufacturer must be shown.
    """
    pattern = mpn_pattern(mpn)
    checked, texts = [], {}

    def page_of(url, title, text, ctype, via):
        return {'requested_url': url, 'final_url': url, 'http_status': 200, 'content_type': ctype,
                'text': text, 'title': title, 'via': via, 'error': '' if text else 'No readable text'}

    for p in pages:
        if any(_same_url(c['url'], p['url']) for c in checked):
            continue
        entry = _evaluate({'url': p['url'], 'title': p['title']},
                          page_of(p['url'], p['title'], p['text'], p['content_type'], 'claude-fetch'),
                          pattern, manufacturer_name, 'claude', website)
        if entry['passed'] or not any(_same_url(r['url'], p['url']) for r in search_results):
            checked.append(entry)
            texts[p['url']] = p['text']
    for r in search_results:
        if len(checked) >= CLAUDE_MAX_EVIDENCE:
            break
        if any(_same_url(c['url'], r['url']) and c['passed'] for c in checked):
            continue
        text = f"{r.get('title') or ''} {unquote(urlparse(r['url']).path)}".strip()
        entry = _evaluate({'url': r['url'], 'title': r.get('title') or ''},
                          page_of(r['url'], r.get('title') or '', text, 'text/html', 'claude-search'),
                          pattern, manufacturer_name, 'claude', website)
        if entry['mpn_found']:
            entry['snippet'] = f"Search result: {r.get('title') or r['url']}"[:400]
        checked = [c for c in checked if not _same_url(c['url'], r['url'])] + [entry]
        texts.setdefault(r['url'], text)
    return checked[:CLAUDE_MAX_EVIDENCE], texts


def _ollama_read(ctx, checked, texts, history, record):
    """
    Local model (MPN_AI_ENGINE=ollama): reads the pages that passed the evidence check and returns
    product name / category / attributes / mismatches. Nothing passed -> nothing to read, no call.
    An Ollama problem is recorded in the history; the status still comes from the evidence check.
    """
    from library.services.ollama_client import OllamaError, call_ollama, model_name

    record.model_used = f'ollama:{model_name()}'[:60]
    if not any(c['passed'] for c in checked):
        return None
    try:
        ai, raw = call_ollama(build_extract_prompt(ctx, checked, texts))
    except OllamaError as exc:
        logger.warning('Ollama call failed for %s: %s', ctx['mpn'], exc)
        history['error'] = str(exc)[:500]
        return None
    history['raw_response'] = ai if isinstance(ai, dict) else {'unparsed_text': (raw or '')[:20000]}
    if not isinstance(ai, dict):
        history['error'] = 'Ollama answer was not valid JSON'
        return None
    return ai


# ---------------------------------------------------------------------------
# template mapping
# ---------------------------------------------------------------------------

def _match_value(template, attribute_id, text):
    """Find a ValueMaster row for the extracted text. Returns (ValueMaster or None)."""
    norm = normalize(text)
    if not norm:
        return None
    # 1) values already used for this template + attribute (closest to how the team writes them)
    used_ids = set(ClassificationValueAttribute.objects.filter(
        template__template_id=template.template_id, attribute_id=attribute_id, value__isnull=False
    ).values_list('value_id', flat=True)[:2000])
    used_ids |= set(ItemMasterAttribute.objects.filter(
        template__template_id=template.template_id, attribute_id=attribute_id, value__isnull=False
    ).values_list('value_id', flat=True)[:2000])
    best, best_score = None, 0
    for vm in ValueMaster.objects.filter(id__in=used_ids):
        score = max(fuzz.ratio(norm, vm.normalized_description or ''), fuzz.ratio(norm, vm.normalized_abbreviation or ''))
        if score > best_score:
            best, best_score = vm, score
    if best and best_score >= 90:
        return best
    # 2) exact (normalized) match anywhere in the value master
    return ValueMaster.objects.filter(Q(normalized_description=norm) | Q(normalized_abbreviation=norm)).order_by('id').first()


def map_attributes(record, template):
    """Match verified values to the template's mandatory attributes and to ValueMaster rows."""
    result = {'attributes': [], 'suggestions': [], 'mandatory_total': 0, 'mandatory_found': 0,
              'mandatory_missing': [], 'extracted_count': 0, 'unverified_count': 0}
    if not record or not template:
        return result
    specs = record.specs or []
    result['extracted_count'] = sum(1 for s in specs if s.get('verified'))
    result['unverified_count'] = sum(1 for s in specs if not s.get('verified'))

    data_sources = {
        t: DataSourceMaster.objects.filter(dataSource_value__iexact=name).values_list('id', flat=True).first()
        for t, name in DATA_SOURCE_NAMES.items()
    }
    usable = record.status in ('VERIFIED', 'PARTIAL')
    mandatory = list(template.attributes.filter(mandatory=True).select_related('attribute').order_by('sequence_number'))
    result['mandatory_total'] = len(mandatory)

    for ma in mandatory:
        attr_name = ma.attribute.attribute_value
        attr_norm = normalize(attr_name)
        candidates = [s for s in specs if normalize(s.get('name')) == attr_norm] or \
                     [s for s in specs if fuzz.ratio(attr_norm, normalize(s.get('name'))) >= 90]
        verified = [s for s in candidates if s.get('verified')]
        if not verified or not usable:
            result['mandatory_missing'].append(attr_name)
            for s in candidates:
                result['suggestions'].append({'attribute_id': ma.attribute_id, 'attribute_name': attr_name,
                                              'extracted_value': s.get('value'), 'source_url': s.get('source_url'),
                                              'reason': s.get('reason') or 'Part number not verified'})
            continue
        values = {_alnum(s['value']) for s in verified}
        if len(values) > 1:
            result['mandatory_missing'].append(attr_name)
            result['attributes'].append({'attribute_id': ma.attribute_id, 'attribute_name': attr_name,
                                         'extracted_value': ' | '.join(s['value'] for s in verified),
                                         'value_id': None, 'value_text': '', 'source_url': verified[0]['source_url'],
                                         'source_type': verified[0]['source_type'], 'datasource_id': None,
                                         'status': 'REVIEW'})
            continue
        spec = verified[0]
        vm = _match_value(template, ma.attribute_id, spec['value'])
        result['mandatory_found'] += 1
        result['attributes'].append({
            'attribute_id': ma.attribute_id,
            'attribute_name': attr_name,
            'extracted_value': spec['value'],
            'value_id': vm.id if vm else None,
            'value_text': vm.item_value_description if vm else '',
            'value_abbreviation': vm.item_value_abbreviation if vm else '',
            'source_url': spec['source_url'],
            'source_type': spec['source_type'],
            'datasource_id': data_sources.get(spec['source_type']),
            'status': 'VERIFIED' if vm else 'NO_VALUE_MATCH',
        })
    return result


def serialize(record, extra, mapping):
    status_value = extra.get('status_override') or (record.status if record else 'UNVERIFIED')
    show_url = record is not None and status_value in ('VERIFIED', 'PARTIAL', 'REVIEW') and not extra.get('status_override')
    return {
        'enabled': True,
        'status': status_value,
        'cached': extra.get('cached', False),
        'message': extra.get('message') or (record.message if record else ''),
        'mpn': record.mpn if record else '',
        'product_name': record.product_name if record else '',
        'product_category': record.product_category if record else '',
        'manufacturer_match': record.manufacturer_match if record else False,
        'source_url': record.source_url if show_url else '',
        'source_type': record.source_type if show_url else '',
        'evidence_snippet': record.evidence_snippet if show_url else '',
        'mismatch_notes': record.mismatch_notes if record else '',
        'verified_at': record.verified_at if record else None,
        'sources': record.sources if record else [],
        'specs': record.specs if record else [],
        **mapping,
    }


def verify_for_item(manufacturer_id, mpn, item_code, template_id, force=False, user_id=None):
    manufacturer = ManufacturerDetails.objects.get(pk=manufacturer_id)
    template = (ClassificationMaster.objects.select_related('noun', 'modifier1', 'modifier2', 'modifier3')
                .filter(template_id=template_id).first()) if template_id else None
    record, extra = verify(manufacturer, mpn, item_code=item_code, template=template, force=force, user_id=user_id)
    fill = fill_attributes_enabled()
    data = serialize(record, extra, map_attributes(record, template) if fill and not extra.get('status_override') else
                     map_attributes(None, None))
    data['attributes_enabled'] = fill
    if not fill:
        data['specs'] = []
    data['manufacturer_id'] = manufacturer.pk
    data['manufacturer_name'] = manufacturer.manufacturer_name
    data['manufacturer_code'] = manufacturer.manufacturer_code
    data['mpn'] = data['mpn'] or mpn
    return data


# ---------------------------------------------------------------------------
# user confirmation ("Search on Google" in the user's own browser, then paste the page link)
# ---------------------------------------------------------------------------

def _read_for_confirmation(url, mpn, manufacturer_name):
    """Check one user-supplied page: plain HTTP first, then the headless browser if available."""
    from library.services import web_reader

    pattern = mpn_pattern(mpn)
    cand = {'url': url, 'title': ''}
    if ai_engine() == 'claude':
        # Claude only: Claude opens the page; this server downloads nothing
        from library.services.claude_client import ClaudeError, read_page
        try:
            page = read_page(url)
        except ClaudeError as exc:
            page = {'requested_url': url, 'final_url': url, 'http_status': None, 'content_type': '',
                    'text': '', 'title': '', 'via': 'claude', 'error': str(exc)[:200]}
        return _evaluate(cand, page, pattern, manufacturer_name, 'user')
    page = fetch_page(url)
    entry = _evaluate(cand, page, pattern, manufacturer_name, 'user')
    if not entry['passed'] and web_reader.available():
        try:
            with web_reader.BrowserSession() as browser:
                page2 = browser.read(url)
            entry2 = _evaluate(cand, page2, pattern, manufacturer_name, 'user')
            if entry2['passed'] or (page2['text'] and not page2['error']):
                entry = entry2
        except Exception as exc:  # noqa: BLE001
            logger.warning('Headless browser unavailable: %s', exc)
    return entry


def confirm_by_user(manufacturer_id, mpn, url, user_id=None, username='', manual=False):
    """
    The user found the part on a page (e.g. via Google in their own browser) and gives its link.
    - The server opens the link: if it shows the exact part number and the manufacturer, the part is
      Verified (official manufacturer site) or Partially Verified (other site), "confirmed by <user>".
    - If the server cannot see it there and manual=True, it is saved as Partially Verified,
      "confirmed manually by <user>" (yellow, traceable in history).
    Returns (response_dict, error_dict_or_None).
    """
    manufacturer = ManufacturerDetails.objects.get(pk=manufacturer_id)
    url = (url or '').strip()
    if not _is_public_url(url):
        return None, {'ok': False, 'message': 'Enter a valid public web link (http:// or https://).'}

    entry = _read_for_confirmation(url, mpn, manufacturer.manufacturer_name)
    who = username or 'user'
    if entry['passed']:
        official = entry['source_type'] in OFFICIAL_TYPES
        status_value = 'VERIFIED' if official else 'PARTIAL'
        message = (f'Confirmed by {who}: the page shows this part number and the manufacturer'
                   + ('' if official else ' (not the manufacturer\'s own website).'))
    elif manual:
        status_value = 'PARTIAL'
        reason = entry['error'] or ('part number not found on the page' if not entry['mpn_found']
                                    else 'manufacturer name not found on the page')
        message = f'Confirmed manually by {who}; the server could not check the page ({reason}).'
    else:
        if entry['error']:
            reason = f"the page could not be read ({entry['error']})"
        elif not entry['mpn_found']:
            reason = f'the part number {mpn} was not found on the page'
        else:
            reason = f'the manufacturer name "{manufacturer.manufacturer_name}" was not found on the page'
        return None, {'ok': False, 'can_confirm_manually': True, 'message': f'Not confirmed: {reason}.',
                      'source': {k: entry.get(k) for k in ('url', 'source_type', 'http_status', 'mpn_found',
                                                           'manufacturer_found', 'error')}}

    now = timezone.now()
    key = normalize_mpn(mpn)
    record = MpnVerification.objects.filter(manufacturer=manufacturer, normalized_mpn=key).first() \
        or MpnVerification(manufacturer=manufacturer, normalized_mpn=key, created_by=user_id)
    record.mpn = mpn
    record.modified_by = user_id
    record.status = status_value
    record.message = message[:500]
    record.product_name = (entry.get('title') or record.product_name or '')[:255]
    record.manufacturer_match = bool(entry['manufacturer_found'])
    record.source_url = entry['url'][:2000]
    record.source_type = entry['source_type']
    record.evidence_snippet = entry['snippet']
    record.sources = [entry] + [s for s in (record.sources or []) if not _same_url(s.get('url'), entry['url'])][:9]
    record.model_used = 'user confirmed' if entry['passed'] else 'user confirmed (manual)'
    record.verified_at = now
    record.expires_at = now + timedelta(days=int(getattr(settings, 'MPN_VERIFY_CACHE_DAYS', 90)))
    record.save()
    MpnVerificationHistory.objects.create(
        verification=record, status=status_value, created_by=user_id, triggered_by='user',
        gemini_called=False, raw_response=None, sources_checked=[entry],
        error='' if entry['passed'] else f"manual: {entry['error'] or 'not found on page'}"[:500])

    data = serialize(record, {'cached': False, 'status_override': None, 'message': record.message},
                     map_attributes(None, None))
    data.update({'attributes_enabled': False, 'specs': [], 'manufacturer_id': manufacturer.pk,
                 'manufacturer_name': manufacturer.manufacturer_name,
                 'manufacturer_code': manufacturer.manufacturer_code, 'ok': True})
    return data, None
