"""
Gemini with Google Search grounding and URL context: Google searches the web and reads the pages itself.

Used by "Search specifications" (mpn_google_check.py). Search is always on here: when Google refuses it (HTTP 429:
no Search quota on the key, or a limit is reached) GeminiQuotaError is raised; there is never an answer from the
model's memory. The key stays on the server (GEMINI_API_KEY in ex3/.env).

Google's terms for grounded results: this server does not open the links itself, does not cache the results, and
returns Google's Search Suggestions, which must be shown together with them.
"""
import time

import requests
from django.conf import settings

from library.services import mpn_verifier as mv

TIMEOUT = 120                 # seconds: Google searches and reads several pages
RETRIES = 1                   # network problem / HTTP 5xx


# what went wrong -> what the user can do about it; Google's own words are shown next to it
REASONS = {
    'INVALID_KEY': 'The Gemini API key is not valid. Check GEMINI_API_KEY on the server.',
    'ACCESS_DENIED': 'This Gemini API key has no access to the Gemini API or to this model.',
    'BILLING': 'Billing is not enabled on the Google AI project of this API key. Google Search needs it.',
    'QUOTA': 'Google Search quota exceeded: the limit is used up, or billing is not enabled on the Google AI project '
             'of this API key.',
    'MODEL': 'The Gemini model is not available for this API key. Check GEMINI_MODEL on the server.',
    'SEARCH_UNAVAILABLE': 'Google Search grounding is not available for this model or API key.',
    'NETWORK': 'Google could not be reached, or did not answer in time. Try again.',
    'SERVER': 'Google Gemini has a temporary problem. Try again later.',
    'OTHER': 'Google Gemini refused the request.',
}


def _failure(code, detail=''):
    """The exception to raise, with .code (a key of REASONS) and .detail (Google's own message, never the key)."""
    exc = (mv.GeminiQuotaError if code in ('QUOTA', 'BILLING') else mv.GeminiError)(REASONS[code])
    exc.code = code
    exc.detail = (detail.replace(settings.GEMINI_API_KEY, '***') if settings.GEMINI_API_KEY else detail).strip()[:500]
    return exc


def _refusal(http_status, error):
    """Google's error answer (not HTTP 200) -> exception."""
    message = str(error.get('message') or '')
    text = f'{message} {error.get("details") or ""}'.lower()
    if http_status == 429:
        # "free_tier" limits are named only for projects without billing
        code = 'BILLING' if 'free_tier' in text or 'freetier' in text else 'QUOTA'
    elif http_status == 401 or 'api_key_invalid' in text or 'api key not valid' in text or 'api key expired' in text:
        code = 'INVALID_KEY'
    elif 'billing' in text:
        code = 'BILLING'
    elif http_status == 403:
        code = 'ACCESS_DENIED'
    elif http_status == 404:
        code = 'MODEL'
    elif http_status == 400 and any(w in text for w in ('google_search', 'search grounding', 'url_context', 'tool')):
        code = 'SEARCH_UNAVAILABLE'
    else:
        code = 'SERVER' if http_status >= 500 else 'OTHER'
    return _failure(code, f'HTTP {http_status}: {message}')


def _error_of(resp):
    try:
        error = resp.json().get('error')
    except (ValueError, AttributeError):
        error = None
    return error if isinstance(error, dict) else {}


def _post(body):
    url = mv.GEMINI_URL.format(model=settings.GEMINI_MODEL)
    headers = {'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'}
    for attempt in range(RETRIES + 1):
        mv._throttle()
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=TIMEOUT)
        except requests.Timeout:
            failure = _failure('NETWORK', f'No answer within {TIMEOUT} seconds')
        except requests.RequestException:
            failure = _failure('NETWORK', 'Connection failed')
        else:
            if resp.status_code < 500:
                return resp
            failure = _refusal(resp.status_code, _error_of(resp))
        if attempt < RETRIES:
            time.sleep(2)
    raise failure


def grounded_search(prompt):
    """
    Returns {'ai': parsed JSON or None, 'queries': [searches made], 'links': [{'url', 'title'}] found by Google Search,
             'pages': [URLs Google opened and read], 'suggestions': HTML of the Search Suggestions}.
    Raises GeminiQuotaError / GeminiError with .code and .detail (_failure).
    """
    resp = _post({
        'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
        'tools': [{'google_search': {}}, {'url_context': {}}],
        'generationConfig': {'temperature': 0},
    })
    if resp.status_code != 200:
        raise _refusal(resp.status_code, _error_of(resp))
    try:
        data = resp.json()
    except ValueError:
        raise _failure('SERVER', 'Unreadable answer')
    candidate = (data.get('candidates') or [{}])[0]
    parts = (candidate.get('content') or {}).get('parts') or []
    text = ''.join(p.get('text', '') for p in parts if not p.get('thought'))
    grounding = candidate.get('groundingMetadata') or {}
    webs = [c.get('web') or {} for c in grounding.get('groundingChunks') or []]
    ai = mv._parse_json(text)
    return {
        'ai': ai if isinstance(ai, dict) else None,
        'queries': grounding.get('webSearchQueries') or [],
        'links': [{'url': w['uri'], 'title': w.get('title') or ''} for w in webs if w.get('uri')],
        'pages': [u.get('retrievedUrl') for u in (candidate.get('urlContextMetadata') or {}).get('urlMetadata') or []
                  if u.get('urlRetrievalStatus') == 'URL_RETRIEVAL_STATUS_SUCCESS' and u.get('retrievedUrl')],
        'suggestions': (grounding.get('searchEntryPoint') or {}).get('renderedContent') or '',
    }
