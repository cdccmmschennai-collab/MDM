"""
Attribute value verification for Material Enrichment Update (item-master-2, Attributes table "Verify" column).

For each attribute row with a value, decide whether the value really appears in the content of its source:
  - the row's own URL (Data Source = Web Source / Third Party Website), when it has one; otherwise
  - the pages that confirmed the item's manufacturer part numbers (MpnVerification with status
    VERIFIED / PARTIAL: its source_url and the sources that passed the part number + manufacturer check).

Pages are opened by this server (plain HTTP, then the headless browser for pages built by JavaScript when it
is installed) with the same safe fetcher as part number verification (public http(s) URLs only). No AI is
called, so the check costs nothing; page text is cached for a few hours.

A value counts as found when its description or abbreviation appears on the page as a whole phrase
(separator differences allowed: "Circuit-Breaker" = "CIRCUIT BREAKER"). Short or numeric values ("2", "20A")
also need the attribute name nearby, so a number that merely occurs somewhere on the page is not enough.

Each row then gets one of three statuses (field "status"):
  - verified: the value is found AND the page's label right before it is the attribute name itself
              ("Frequency: 60" for FREQUENCY = 60);
  - check:    the value is found, but under a different label ("Actual Frequency: 60" for FREQUENCY = 60,
              or no matching label in front of it);
  - review:   the value is not found on the source, or there was no readable source to compare with.
"""
import hashlib
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from django.core.cache import cache

from library.models import MpnVerification
from library.services import mpn_verifier

logger = logging.getLogger(__name__)

MAX_PAGES = 6                 # pages opened per request
MAX_ROWS = 200
PAGE_CACHE_SECONDS = 6 * 3600
FAILED_CACHE_SECONDS = 10 * 60
NEAR_CHARS = 200              # "attribute name nearby" window for short / numeric values
SEP = r'[\s\-/._,:]*'

# attribute-name words too generic to prove the value belongs to this attribute
_NAME_STOP = {'TYPE', 'THE', 'AND', 'FOR', 'WITH', 'OF', 'NO', 'NUMBER'}

# heading check: what may stand between a label and its value ("Frequency: 60", "Frequency = 60", "Frequency | 60")
LABEL_GAP = r'[\s:=\-–—|>]*'
LABEL_WINDOW = 120            # characters before the value searched for its label
# a word in front of the attribute name that makes the page's label a different one
# ("Actual Frequency" is not "Frequency"); only counted when it is part of the same label (space / hyphen between)
_LABEL_QUALIFIERS = {
    'ACTUAL', 'NOMINAL', 'RATED', 'MAX', 'MAXIMUM', 'MIN', 'MINIMUM', 'OPERATING', 'WORKING', 'DESIGN',
    'TYPICAL', 'NET', 'GROSS', 'OUTER', 'INNER', 'OUTSIDE', 'INSIDE', 'TOTAL', 'OVERALL', 'INPUT', 'OUTPUT',
    'PRIMARY', 'SECONDARY', 'AVERAGE', 'AVG', 'PEAK', 'CONTINUOUS', 'AMBIENT', 'TEST', 'RECOMMENDED',
    'ALLOWABLE', 'PERMISSIBLE', 'MEAN', 'EFFECTIVE', 'RESIDUAL', 'STARTING',
}

VERIFIED, CHECK, REVIEW = 'verified', 'check', 'review'


def _phrase_pattern(text):
    """Whole-phrase pattern for a value: letters/digits in order, any usual separator between them."""
    chars = [c for c in (text or '') if c.isalnum()]
    if not chars:
        return None
    return re.compile(r'(?<![A-Za-z0-9])' + SEP.join(re.escape(c) for c in chars) + r'(?![A-Za-z0-9])', re.IGNORECASE)


def _is_weak(value):
    """Short or numeric values ('2', 'C', '20A', '30 MM') can occur anywhere on a page."""
    alnum = re.sub(r'[^A-Za-z0-9]', '', value or '')
    letters = re.sub(r'[^A-Za-z]', '', alnum)
    return len(alnum) <= 3 or len(letters) <= 2


def _name_words(attribute_name):
    words = re.findall(r'[A-Za-z]{3,}', attribute_name or '')
    return [w for w in words if w.upper() not in _NAME_STOP]


def _label_names(attribute_name):
    """Label forms of the attribute name: as written, and without a bracketed unit ("SIZE (MM)" -> "SIZE")."""
    full = (attribute_name or '').strip()
    bare = re.sub(r'\([^)]*\)|\[[^\]]*\]', ' ', full).strip()
    return [n for n in dict.fromkeys([full, bare]) if n and _phrase_pattern(n)]


def heading_matches(text, value_start, attribute_name):
    """
    Is the page's label right before the value (at value_start) the attribute name itself?
    "Frequency: 60" -> True; "Actual Frequency: 60" -> False (different label); "Voltage: 60" -> False.
    """
    before = text[max(0, value_start - LABEL_WINDOW):value_start]
    for name in _label_names(attribute_name):
        label = re.search(_phrase_pattern(name).pattern + LABEL_GAP + r'$', before, re.IGNORECASE)
        if not label:
            continue
        prev = re.search(r'([A-Za-z]+)[\s\-]*$', before[:label.start()])
        if prev and prev.group(1).upper() in _LABEL_QUALIFIERS:
            continue
        return True
    return False


def match_value(text, value, abbreviation='', attribute_name=''):
    """
    (found, heading_ok, snippet): is the value (or its abbreviation) on the page, and is it shown under the
    attribute name itself. An occurrence under the right heading is preferred over the first one found.
    """
    if not text:
        return False, False, ''
    names = _name_words(attribute_name)
    first_snippet = None
    for candidate in [v for v in (value, abbreviation) if (v or '').strip()]:
        pattern = _phrase_pattern(candidate)
        if not pattern:
            continue
        for m in pattern.finditer(text):
            start, end = max(0, m.start() - NEAR_CHARS), min(len(text), m.end() + NEAR_CHARS)
            window = text[start:end]
            if _is_weak(candidate):
                if not names or not any(re.search(r'(?<![A-Za-z])' + re.escape(w), window, re.IGNORECASE) for w in names):
                    continue
            s, e = max(0, m.start() - 80), min(len(text), m.end() + 80)
            snippet = ('…' if s else '') + text[s:e].strip() + ('…' if e < len(text) else '')
            if heading_matches(text, m.start(), attribute_name):
                return True, True, snippet
            if first_snippet is None:
                first_snippet = snippet
    if first_snippet is not None:
        return True, False, first_snippet
    return False, False, ''


def find_value(text, value, abbreviation='', attribute_name=''):
    """(found, snippet): is the value (or its abbreviation) on the page."""
    found, _heading, snippet = match_value(text, value, abbreviation, attribute_name)
    return found, snippet


# ---------------------------------------------------------------------------
# sources
# ---------------------------------------------------------------------------

def manufacturer_source_urls(manufacturers):
    """Pages that confirmed the item's part numbers: [(url, label)], official sources first."""
    urls = []
    for m in manufacturers or []:
        mfr_id = m.get('manufacturer_id')
        key = mpn_verifier.normalize_mpn(m.get('mpn'))
        if not mfr_id or not key:
            continue
        record = MpnVerification.objects.filter(manufacturer_id=mfr_id, normalized_mpn=key,
                                                status__in=('VERIFIED', 'PARTIAL')).first()
        if not record:
            continue
        label = f"{m.get('mpn')}"
        passed = [s for s in (record.sources or []) if isinstance(s, dict) and s.get('passed') and s.get('url')]
        passed.sort(key=lambda s: s.get('source_type') not in mpn_verifier.OFFICIAL_TYPES)
        for url in [record.source_url] + [s['url'] for s in passed]:
            if url and not any(mpn_verifier._same_url(url, u) for u, _ in urls):
                urls.append((url, label))
    return urls


def _cache_key(url):
    return 'attr-verify-page:' + hashlib.sha1(url.strip().encode('utf-8')).hexdigest()


def _read_pages(urls):
    """{url: {'text', 'error'}} for up to MAX_PAGES urls (cached; HTTP in parallel, then the browser)."""
    from library.services import web_reader

    pages, todo = {}, []
    for url in urls[:MAX_PAGES]:
        hit = cache.get(_cache_key(url))
        if hit is not None:
            pages[url] = hit
        else:
            todo.append(url)
    if not todo:
        return pages

    with ThreadPoolExecutor(max_workers=min(4, len(todo))) as pool:
        fetched = dict(zip(todo, pool.map(mpn_verifier.fetch_page, todo)))

    # pages built by JavaScript (or blocking plain HTTP): one headless browser for all of them
    retry = [u for u in todo if not fetched[u]['text'] and mpn_verifier._is_public_url(u)]
    if retry and web_reader.available():
        try:
            with web_reader.BrowserSession() as browser:
                for url in retry:
                    page = browser.read(url)
                    if page.get('text'):
                        fetched[url] = page
        except Exception as exc:  # noqa: BLE001 - the browser is optional
            logger.warning('Headless browser unavailable: %s', exc)

    for url in todo:
        page = fetched[url]
        entry = {'text': page.get('text') or '', 'error': '' if page.get('text') else (page.get('error') or 'empty page')}
        cache.set(_cache_key(url), entry, PAGE_CACHE_SECONDS if entry['text'] else FAILED_CACHE_SECONDS)
        pages[url] = entry
    return pages


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------

def verify_rows(rows, manufacturers):
    """
    rows: [{key, attribute_name, value, abbreviation, url}]; manufacturers: [{manufacturer_id, mpn}].
    Returns [{key, status, valid, checked, heading_match, reason, source_url, snippet}] in the same order.
    status: verified (value + heading found) / check (value found, different heading) / review (not found or
    no readable source). valid / checked keep their meaning: value found / a source page was read.
    """
    rows = [r for r in (rows or []) if isinstance(r, dict)][:MAX_ROWS]
    mfr_urls = manufacturer_source_urls(manufacturers)

    own = []
    for r in rows:
        url = str(r.get('url') or '').strip()
        if url and re.match(r'^https?://', url, re.IGNORECASE) and url not in own:
            own.append(url)
    # each row's own URL first, then the manufacturer pages, within the page limit
    wanted = own + [u for u, _ in mfr_urls if u not in own]
    pages = _read_pages(wanted)

    results = []
    for r in rows:
        value = str(r.get('value') or '').strip()
        abbreviation = str(r.get('abbreviation') or '').strip()
        name = str(r.get('attribute_name') or '')
        url = str(r.get('url') or '').strip()
        # checked: a source page was actually read (valid=False then means "not on the page" = mismatched;
        # unchecked means there was nothing readable to compare with = still needs verifying)
        out = {'key': r.get('key'), 'status': REVIEW, 'valid': False, 'checked': False, 'heading_match': False,
               'reason': '', 'source_url': '', 'snippet': ''}
        other_heading = f'under a different heading than "{name.strip()}"' if name.strip() else 'under a different heading'

        if not value:
            out['reason'] = 'No value'
        elif url:
            page = pages.get(url)
            if not re.match(r'^https?://', url, re.IGNORECASE):
                out['reason'] = 'The source URL is not a web link'
            elif page is None:
                out['reason'] = 'Source page not checked (too many pages)'
            elif not page['text']:
                out['reason'] = f"Source page could not be read ({page['error']})"
            else:
                found, heading_ok, snippet = match_value(page['text'], value, abbreviation, name)
                out.update(source_url=url, valid=found, checked=True, heading_match=heading_ok, snippet=snippet,
                           status=(VERIFIED if heading_ok else CHECK) if found else REVIEW,
                           reason=('Value and heading found on the source page' if heading_ok
                                   else f'Value found on the source page, {other_heading}') if found
                           else 'Value not found on the source page')
        elif not mfr_urls:
            out['reason'] = 'No source: add a source URL or a verified manufacturer part number'
        else:
            readable = [(u, label) for u, label in mfr_urls if pages.get(u, {}).get('text')]
            out['checked'] = bool(readable)
            # a page showing the value under the right heading wins; otherwise the first page that has the value
            for u, label in readable:
                found, heading_ok, snippet = match_value(pages[u]['text'], value, abbreviation, name)
                if found and (heading_ok or out['status'] == REVIEW):
                    out.update(valid=True, source_url=u, snippet=snippet, heading_match=heading_ok,
                               status=VERIFIED if heading_ok else CHECK,
                               reason=(f'Value and heading found on the verified source of part number {label}'
                                       if heading_ok else
                                       f'Value found on the verified source of part number {label}, {other_heading}'))
                    if heading_ok:
                        break
            if not out['valid']:
                out['reason'] = ('Value not found on the verified manufacturer part number sources' if readable
                                 else 'The verified manufacturer sources could not be read')
        results.append(out)
    return results
