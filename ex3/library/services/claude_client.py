"""
Claude (Anthropic API) for part number verification - used when MPN_AI_ENGINE=claude.

Claude searches the web itself (server-side web_search / web_fetch tools, run by Anthropic) and
answers with the same JSON as the Gemini prompt (build_prompt): exists, product, sources, attributes.
The verifier then opens every source URL on this server and decides the status from what the pages
really show (mpn_verifier._evaluate / _decide_status), exactly as for Gemini.

Settings (.env): ANTHROPIC_API_KEY, CLAUDE_MODEL (default claude-opus-5-5), CLAUDE_EFFORT (default
medium), CLAUDE_DAILY_LIMIT (calls per day, cost guard), CLAUDE_MAX_SEARCHES (web searches per part).
"""
import base64
import logging
import re

import anthropic
from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT = 240                 # seconds per request; web search turns can take a while
MAX_CONTINUATIONS = 3         # "pause_turn": the server-side search loop asks to be resumed

_client = None


class ClaudeError(Exception):
    """Claude call failed (key, network, refusal, bad answer)."""


class ClaudeQuotaError(ClaudeError):
    """Rate limit or spending limit on the Anthropic account."""


def model_name():
    return getattr(settings, 'CLAUDE_MODEL', '') or 'claude-opus-5-5'


def enabled():
    return bool(getattr(settings, 'ANTHROPIC_API_KEY', ''))


def _get_client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=TIMEOUT, max_retries=2)
    return _client


def _tools():
    searches = int(getattr(settings, 'CLAUDE_MAX_SEARCHES', 5))
    return [
        {'type': 'web_search_20260209', 'name': 'web_search', 'max_uses': searches},
        {'type': 'web_fetch_20260209', 'name': 'web_fetch', 'max_uses': searches},
    ]


def _sources(content):
    """Pages Claude found or read (like Gemini's grounding links): [{'url', 'title'}]."""
    found, seen = [], set()
    for block in content:
        btype = getattr(block, 'type', '')
        items = []
        if btype == 'web_search_tool_result' and isinstance(block.content, list):   # error results are objects
            items = [(r.url, getattr(r, 'title', '') or '') for r in block.content if getattr(r, 'url', None)]
        elif btype == 'web_fetch_tool_result' and getattr(block.content, 'url', None):
            items = [(block.content.url, '')]
        for url, title in items:
            if url not in seen:
                seen.add(url)
                found.append({'url': url, 'title': title})
    return found


def _documents(content):
    """
    Text of the pages Claude opened with web_fetch: [{'url', 'title', 'text', 'content_type'}].
    PDFs (datasheets, catalogues) come back base64-encoded and are converted to text here.
    """
    from library.services.mpn_verifier import _pdf_to_text

    pages = []
    for block in content:
        if getattr(block, 'type', '') != 'web_fetch_tool_result':
            continue
        result = block.content
        if getattr(result, 'type', '') != 'web_fetch_result':      # fetch error: nothing to read
            continue
        doc = result.content
        source = doc.source
        if source.type == 'base64':
            try:
                text = _pdf_to_text(base64.b64decode(source.data)) or ''
            except (ValueError, TypeError):
                text = ''
            ctype = 'application/pdf'
        else:
            text, ctype = source.data or '', getattr(source, 'media_type', '') or 'text/plain'
        pages.append({'url': result.url, 'title': doc.title or '', 'content_type': ctype,
                      'text': re.sub(r'\s+', ' ', text).strip()})
    return pages


def _answer_text(content):
    """The final text answer (the JSON comes last, after any notes between searches)."""
    texts = [b.text for b in content if getattr(b, 'type', '') == 'text' and b.text.strip()]
    return texts[-1] if texts else ''


def call_claude(prompt, tools=None, effort=None):
    """
    Returns {'ai': parsed JSON dict or None, 'sources': search results [{'url','title'}],
             'pages': pages Claude read [{'url','title','text','content_type'}], 'raw': answer text,
             'searches': number of web searches}.
    Raises ClaudeQuotaError / ClaudeError.
    """
    from library.services.mpn_verifier import _parse_json

    messages = [{'role': 'user', 'content': prompt}]
    content, searches = [], 0
    try:
        for _ in range(1 + MAX_CONTINUATIONS):
            response = _get_client().beta.messages.create(
                model=model_name(),
                max_tokens=16000,
                output_config={'effort': effort or getattr(settings, 'CLAUDE_EFFORT', 'medium')},
                tools=tools or _tools(),
                messages=messages,
                # if a safety check declines the request, the API retries it on a suitable fallback model
                betas=['server-side-fallback-2026-07-01'],
                fallbacks='default',
            )
            content.extend(response.content)
            usage = response.usage
            searches += getattr(getattr(usage, 'server_tool_use', None), 'web_search_requests', 0) or 0
            logger.info('Claude %s: in=%s out=%s searches=%s stop=%s request=%s', response.model,
                        usage.input_tokens, usage.output_tokens, searches, response.stop_reason,
                        getattr(response, '_request_id', ''))
            if response.stop_reason != 'pause_turn':
                break
            # long server-side search loop: send the turn back unchanged and the server continues it
            messages = [messages[0], {'role': 'assistant', 'content': [b.to_dict() for b in response.content]}]
    except anthropic.AuthenticationError:
        raise ClaudeError('Claude API key is not valid (ANTHROPIC_API_KEY in ex3/.env)')
    except anthropic.PermissionDeniedError as exc:
        raise ClaudeError(f'Claude API key not allowed: {exc.message}'[:300])
    except anthropic.RateLimitError as exc:
        raise ClaudeQuotaError(f'Claude rate or spending limit reached: {exc.message}'[:300])
    except anthropic.BadRequestError as exc:
        if 'credit balance' in str(exc.message).lower():
            raise ClaudeQuotaError('Claude account has no credit left - add credit in the Claude Console')
        raise ClaudeError(f'Claude request rejected: {exc.message}'[:300])
    except anthropic.APIStatusError as exc:
        raise ClaudeError(f'Claude API error {exc.status_code}: {exc.message}'[:300])
    except anthropic.APIConnectionError:
        raise ClaudeError('Claude API not reachable (network)')

    if response.stop_reason == 'refusal':
        raise ClaudeError('Claude declined this request')
    raw = _answer_text(content)
    return {'ai': _parse_json(raw), 'sources': _sources(content), 'pages': _documents(content),
            'raw': raw, 'searches': searches}


def read_page(url):
    """
    Claude opens one page (a link the user gives to confirm a part) - same result shape as
    mpn_verifier.fetch_page, so the page check is the same. Raises ClaudeError.
    """
    result = call_claude(
        f'Use web_fetch to open this page: {url}\nThen reply with only: {{"done": true}}',
        tools=[{'type': 'web_fetch_20260209', 'name': 'web_fetch', 'max_uses': 1}], effort='low')
    page = result['pages'][0] if result['pages'] else None
    return {'requested_url': url, 'final_url': page['url'] if page else url, 'http_status': 200 if page else None,
            'content_type': page['content_type'] if page else '', 'text': page['text'] if page else '',
            'title': page['title'] if page else '', 'via': 'claude',
            'error': '' if page and page['text'] else 'Claude could not read the page'}
