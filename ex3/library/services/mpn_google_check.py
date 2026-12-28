"""
Google specification search of Material Enrichment Update ("Search Specifications", and after a part number is entered).

  1. Query: "<part number> specification" (search_query); the user only enters the part number.
  2. One Gemini call with Google Search grounding (gemini_search.py). No other AI or search engine is used, whatever
     MPN_AI_ENGINE says.
  3. This server decides, from the text Google quotes of each page it really found or read:
       VERIFIED       a page shows the exact part number (not a longer or similar one) and the manufacturer
       MFR_MISMATCH   the exact part number is shown, but not with this manufacturer
       PART_MISMATCH  the manufacturer is shown, but not the exact part number
       NOT_FOUND      no such page
  4. Specifications are taken only from VERIFIED pages, each with the text that shows it; short / numeric values only
     next to their label. Distributors are used only when no official page gives any specification.
  5. They are mapped to the class's attributes and to existing Value Master rows (numbers must be the same, not similar).

Nothing is saved: the page shows the result and the user decides. Results are not cached (Google's terms). A history
row of the part number (triggered_by='google') only records that a search was made, for the daily limit
(GEMINI_DAILY_LIMIT). The automatic part number verification is not touched.
"""
import logging
import re
from urllib.parse import urlparse

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rapidfuzz import fuzz

from library.models import (
    ClassificationMaster, DataSourceMaster, ManufacturerDetails, MpnVerification, MpnVerificationHistory, ValueMaster,
    normalize,
)
from library.services import mpn_verifier as mv
from library.services.attribute_verifier import match_value
from library.services.gemini_search import REASONS, grounded_search

logger = logging.getLogger(__name__)

TRIGGER = 'google'                      # MpnVerificationHistory.triggered_by
SECTIONS = ('ELECTRICAL', 'MECHANICAL', 'TECHNICAL', 'GENERAL')
MAX_SPECS = 100

# words that do not identify a manufacturer: "L & T ELECTRICAL" must not match every "electrical" page
_GENERIC = {'electrical', 'electric', 'electronics', 'automation', 'general', 'national', 'american', 'engineering',
            'technologies', 'technology', 'systems', 'products', 'manufacturing', 'solutions', 'controls',
            'inc', 'ltd', 'llc', 'gmbh', 'co', 'corp', 'corporation', 'company', 'limited', 'ag', 'sa', 'plc', 'fze',
            'fzco', 'the', 'and', 'of', 'group', 'international', 'industries', 'industrial', 'bv', 'spa', 'srl',
            'pvt', 'private'}


def search_query(mpn):
    """BB20630C -> 'BB20630C specification'."""
    part = re.sub(r'[\s"]+', ' ', mpn or '').strip()
    return f'{part} specification'


def _brand(name):
    """The identifying words of a manufacturer name: 'SKF GmbH' -> ['skf'], 'L & T ELECTRICAL' -> ['l', 't']."""
    words = [w.lower() for w in re.findall(r'[^\W_]+', name or '')]
    own = [w for w in words if w not in _GENERIC]
    if not own:
        return words
    initials = []
    for w in own:
        if len(w) > 1:
            break
        initials.append(w)
    return initials if len(initials) > 1 else [next((w for w in own if len(w) > 1), own[0])]


def _shows_manufacturer(name, text):
    brand = _brand(name)
    if not brand:
        return False
    pattern = r'(?:[\W_]|and)*'.join(re.escape(w) for w in brand)
    return re.search(r'(?<![^\W_])' + pattern + r'(?![^\W_])', text or '', re.IGNORECASE) is not None


def _host(url):
    host = (urlparse(url or '').hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


def _is_official(url, name, website):
    host, site = _host(url), (website or '').strip().lower()
    site = _host(site if '://' in site else f'//{site}')
    if site and (host == site or host.endswith('.' + site)):
        return True
    # the domain is the name itself: skf.com, acmebearings.com, schneider-electric.com; not skfshop.com
    words, brand = [w.lower() for w in re.findall(r'[^\W_]+', name or '')], _brand(name)
    start = words.index(brand[0]) if brand else 0
    names = {''.join(words[start:end]) for end in range(start + len(brand), len(words) + 1)}
    return any(len(label) >= 3 and label.replace('-', '') in names for label in host.split('.')[:-1])


def build_prompt(ctx, attributes):
    modifiers = ' / '.join(x for x in (ctx['modifier1'], ctx['modifier2'], ctx['modifier3']) if x and x != '--')
    return f"""You verify ONE industrial part number and collect its technical specifications for a material master team.
Use Google Search, and open the pages and PDF datasheets you use. Do not guess, do not use your own knowledge, do not
invent URLs or values.

Manufacturer: {ctx['manufacturer_name']}
Manufacturer website: {ctx['website'] or '(not known)'}
Manufacturer part number (MPN): {ctx['mpn']}
Material description: {ctx['short_desc']}
Noun: {ctx['noun']}
Modifiers: {modifiers}
Attributes of this material class: {'; '.join(attributes) or '(none listed)'}

Tasks:
1. Your FIRST Google search must be exactly: {search_query(ctx['mpn'])}
   Search again (adding the manufacturer name or "datasheet") if it finds no official page or datasheet of this MPN.
2. Find pages that show exactly this MPN and this manufacturer. A similar part number (extra, missing or other
   characters) is a DIFFERENT part: never use its values. If a page or table lists several part numbers, take only the
   row / column of this MPN.
3. Source priority: the manufacturer's own website, the manufacturer's datasheets and PDF documents, authorized
   distributors only if there is no official source.
4. Give EVERY technical specification those pages state for this MPN. Leave out whatever is not stated.
5. Only if there is no such page: list the closest pages as sources instead (this exact MPN of another manufacturer, or
   this manufacturer with a similar part number) and leave "specifications" empty.
6. "mismatches": only clear contradictions between the product and the material description / noun / modifiers.

Answer with ONLY this JSON (no markdown, no comments), at most 5 sources:
{{"sources": [{{"url": "address of the page", "type": "MANUFACTURER | DATASHEET | DISTRIBUTOR | OTHER",
   "evidence": "short text copied exactly from the page that shows the part number and the manufacturer"}}],
  "specifications": [{{"section": "ELECTRICAL | MECHANICAL | TECHNICAL | GENERAL", "name": "as written on the page",
   "attribute": "the class attribute listed above with the same meaning, exactly as listed, else empty",
   "value": "as written on the page", "unit": "", "source_url": "url of one of the sources",
   "evidence": "short text copied exactly from the page that shows the name and the value"}}],
  "mismatches": []}}
If there is no page at all, leave the lists empty."""


def _text(item, key):
    return str(item.get(key) or '').strip()


def _dicts(answer, key):
    items = answer['ai'].get(key)
    return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []


def _checked_sources(answer, mpn, manufacturer):
    """The pages Google really found or read, with what their quoted text shows; the best one first."""
    pattern, name = mv.mpn_pattern(mpn), manufacturer.manufacturer_name
    out = []
    for src in _dicts(answer, 'sources'):
        url, evidence = _text(src, 'url'), _text(src, 'evidence')
        if not url.lower().startswith(('http://', 'https://')):
            continue
        link, page_read = url, any(mv._same_url(url, p) for p in answer['pages'])
        if not page_read:
            # not read by Google: the address could be wrong, so use Google's own link to a result of that website
            link = next((f['url'] for f in answer['links'] if mv._same_url(f['url'], url)
                         or (_host(url) and _host(f"//{f['title'].strip()}") == _host(url))), None)
            if not link:
                continue
        official = _is_official(url, name, manufacturer.website)
        is_pdf = urlparse(url).path.lower().endswith('.pdf') or _text(src, 'type').upper() == 'DATASHEET'
        source = {
            'answer_url': url, 'url': link, 'website': _host(url), 'page_read': page_read,
            'source_type': ('DATASHEET' if is_pdf else 'MANUFACTURER') if official else 'DISTRIBUTOR',
            'part_ok': bool(pattern and pattern.search(evidence)),
            'manufacturer_ok': official or _shows_manufacturer(name, evidence),
        }
        if source['part_ok'] or source['manufacturer_ok']:
            out.append(source)
    # part number + manufacturer, then the exact part number, then the manufacturer only
    out.sort(key=lambda s: (not (s['part_ok'] and s['manufacturer_ok']), not s['part_ok'],
                            s['source_type'] not in mv.OFFICIAL_TYPES, not s['page_read']))
    return out


def _decide(best, mpn, name):
    if best is None:
        return 'NOT_FOUND', f'No reliable source was found for part number {mpn} of {name}.'
    if best['part_ok'] and best['manufacturer_ok']:
        note = '' if best['page_read'] else ' Google Search shows it, but the page itself was not read: open it to check.'
        return 'VERIFIED', f'The exact part number and the manufacturer are confirmed.{note}'
    if best['part_ok']:
        return 'MFR_MISMATCH', f'The part number was found, but not as a part of {name}.'
    return 'PART_MISMATCH', f'{name} was found, but not with exactly this part number.'


def _compact(text):
    """Value without spaces / case, keeping what changes a number: 12.5 is not 125, 230-240 is not 230240."""
    return re.sub(r'[^a-z0-9.\-]', '', (text or '').lower())


def _checked_specs(answer, sources):
    """Specifications shown on a page of exactly this part, without repeats; official pages only when they give any."""
    good = [s for s in sources if s['part_ok'] and s['manufacturer_ok']]
    specs, seen = [], set()
    for item in _dicts(answer, 'specifications')[:MAX_SPECS]:
        name, value, unit = _text(item, 'name')[:100], _text(item, 'value')[:200], _text(item, 'unit')[:20]
        source = next((s for s in good if mv._same_url(s['answer_url'], _text(item, 'source_url'))), None)
        if not source or not name or not value or value.upper() in mv.PLACEHOLDERS:
            continue
        if not match_value(_text(item, 'evidence'), value, attribute_name=name)[0]:
            continue                    # the quoted text does not show this value for this specification
        if unit and _compact(unit) and _compact(value).endswith(_compact(unit)):
            value = re.sub(re.escape(unit) + r'\s*$', '', value, flags=re.IGNORECASE).strip() or value
        official = source['source_type'] in mv.OFFICIAL_TYPES
        key = (normalize(name), _compact(value + unit), official)
        if key in seen:
            continue
        seen.add(key)
        section = _text(item, 'section').upper()
        specs.append({
            'section': section if section in SECTIONS else 'TECHNICAL', 'name': name, 'value': value, 'unit': unit,
            'attribute': _text(item, 'attribute'), 'source_url': source['url'], 'source_type': source['source_type'],
            'page_read': source['page_read'], 'official': official})
    return [s for s in specs if s['official']] or specs


def _value_master(template, attribute_id, text):
    if not any(ch.isdigit() for ch in text):
        return mv._match_value(template, attribute_id, text)
    # numbers must be the same, not just similar: 230-240 VAC is not 220-240 VAC
    norm = normalize(text)
    rows = ValueMaster.objects.filter(Q(normalized_description=norm) | Q(normalized_abbreviation=norm)).order_by('id')
    return next((v for v in rows if _compact(text) in (_compact(v.item_value_description),
                                                       _compact(v.item_value_abbreviation))), None)


def _map(specs, template):
    """Adds to each specification its class attribute and Value Master row, and a status:
    MATCHED, NO_VALUE_MATCH, NO_ATTRIBUTE (the class has none), REVIEW (different values for one attribute).
    Returns the names of the class attributes nothing was found for."""
    attributes = list(template.attributes.select_related('attribute').order_by('sequence_number'))
    by_name = {normalize(a.attribute.attribute_value): a for a in attributes}
    data_sources = {kind: DataSourceMaster.objects.filter(dataSource_value__iexact=name).values_list('id', flat=True).first()
                    for kind, name in mv.DATA_SOURCE_NAMES.items()}
    found = {}
    for spec in specs:
        name = normalize(spec['name'])
        target = by_name.get(normalize(spec.pop('attribute'))) or by_name.get(name) \
            or next((a for n, a in by_name.items() if fuzz.ratio(n, name) >= 90), None)
        spec.update(attribute_id=None, attribute_name='', value_id=None, value_text='', value_abbreviation='',
                    datasource_id=data_sources.get(spec['source_type']), status='NO_ATTRIBUTE')
        if target is None:
            continue
        value = _value_master(template, target.attribute_id, f"{spec['value']} {spec['unit']}".strip())
        spec.update(attribute_id=target.attribute_id, attribute_name=target.attribute.attribute_value,
                    status='MATCHED' if value else 'NO_VALUE_MATCH')
        if value:
            spec.update(value_id=value.id, value_text=value.item_value_description,
                        value_abbreviation=value.item_value_abbreviation)
        found.setdefault(target.attribute_id, []).append(spec)
    for same in found.values():
        if len({_compact(s['value'] + s['unit']) for s in same}) > 1:
            for spec in same:
                spec['status'] = 'REVIEW'
        else:
            for spec in same[1:]:       # the same value under another name: one row fills the attribute
                spec['status'] = 'DUPLICATE'
    return [a.attribute.attribute_value for a in attributes if a.attribute_id not in found]


def _searches_left():
    if mv.gemini_enabled():             # the verification uses Gemini too: one limit for both
        return mv.budget_left()
    today = MpnVerificationHistory.objects.filter(triggered_by=TRIGGER, created_date__date=timezone.now().date())
    return max(0, int(settings.GEMINI_DAILY_LIMIT) - today.count())


def _record(manufacturer, mpn, status, user_id, error=''):
    # a part number not verified yet gets a row without expiry: its automatic verification still runs as usual
    record, _ = MpnVerification.objects.get_or_create(
        manufacturer=manufacturer, normalized_mpn=mv.normalize_mpn(mpn),
        defaults={'mpn': mpn, 'created_by': user_id, 'modified_by': user_id})
    MpnVerificationHistory.objects.create(
        verification=record, status=status, triggered_by=TRIGGER, created_by=user_id, error=error[:500],
        gemini_called=mv.gemini_enabled(),      # never counted for the Claude limit
        raw_response={'query': search_query(mpn)})


def check(manufacturer_id, mpn, item_code, template_id, user_id=None):
    manufacturer = ManufacturerDetails.objects.get(pk=manufacturer_id)
    template = (ClassificationMaster.objects.select_related('noun', 'modifier1', 'modifier2', 'modifier3')
                .get(template_id=template_id))
    name = manufacturer.manufacturer_name
    # api_status is about Google (CONNECTED / ERROR / QUOTA_EXCEEDED), status about the part number: never mixed
    data = {'api_status': 'CONNECTED', 'api_detail': '',
            'query': search_query(mpn), 'mpn': mpn, 'manufacturer_name': name, 'message': '',
            'part_ok': False, 'manufacturer_ok': False, 'source_website': '', 'source_url': '', 'source_type': '',
            'suggestions': '', 'specifications': [], 'not_found': [], 'can_fill': False, 'mismatch_notes': ''}
    if not settings.GEMINI_API_KEY:
        return {**data, 'status': 'DISABLED', 'api_status': 'ERROR',
                'message': 'Google Search is not configured on the server (GEMINI_API_KEY).'}
    if _searches_left() <= 0:
        return {**data, 'status': 'QUOTA_EXCEEDED', 'api_status': 'QUOTA_EXCEEDED',
                'message': 'Daily search limit of this application reached (GEMINI_DAILY_LIMIT) - retry tomorrow.'}
    ctx = mv._context(manufacturer, mpn, item_code, template)
    wanted = list(template.attributes.order_by('sequence_number').values_list('attribute__attribute_value', flat=True))
    try:
        answer = grounded_search(build_prompt(ctx, wanted))
    except (mv.GeminiQuotaError, mv.GeminiError) as exc:
        logger.warning('Google part number check failed for %s: %s %s', mpn, exc.code, exc.detail)
        quota = isinstance(exc, mv.GeminiQuotaError)        # refused, so not counted for the daily limit
        if not quota:
            _record(manufacturer, mpn, 'ERROR', user_id, f'{exc.code} {exc.detail}')
        return {**data, 'status': 'QUOTA_EXCEEDED' if quota else 'ERROR', 'message': str(exc),
                'api_status': 'QUOTA_EXCEEDED' if exc.code == 'QUOTA' else 'ERROR', 'api_detail': exc.detail}

    data['suggestions'] = answer['suggestions']
    searched = answer['queries'] or answer['links']
    if not searched or answer['ai'] is None:
        problem = 'The answer from Google could not be read. Try again.' if searched else \
            f"{REASONS['SEARCH_UNAVAILABLE']} Google answered without searching the web, so the answer was not used."
        _record(manufacturer, mpn, 'ERROR', user_id, problem)
        return {**data, 'status': 'ERROR', 'api_status': 'CONNECTED' if searched else 'ERROR', 'message': problem}

    sources = _checked_sources(answer, mpn, manufacturer)
    best = next(iter(sources), None)
    status, message = _decide(best, mpn, name)
    _record(manufacturer, mpn, status, user_id)
    if best:
        data.update(part_ok=best['part_ok'], manufacturer_ok=best['manufacturer_ok'], source_url=best['url'],
                    source_website=best['website'], source_type=best['source_type'])
    if status == 'VERIFIED':
        specs = _checked_specs(answer, sources)
        mismatches = answer['ai'].get('mismatches')
        mismatches = [m.strip() for m in mismatches if isinstance(m, str) and m.strip()] \
            if isinstance(mismatches, list) else []
        data.update(not_found=_map(specs, template), specifications=specs, can_fill=not mismatches,
                    mismatch_notes='; '.join(mismatches)[:2000])
    return {**data, 'status': status, 'message': message}
