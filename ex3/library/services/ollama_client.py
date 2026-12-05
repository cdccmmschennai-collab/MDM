"""
Local AI for part number verification: Ollama (free, open-source models on this server, nothing leaves it).

Used only when MPN_AI_ENGINE=ollama. The model never decides whether a part exists: it only reads the
source pages the verifier already opened and confirmed (exact part number + manufacturer on the page)
and returns product name / category / attribute values as JSON. Every value is then checked against
the page text by mpn_verifier._verify_attributes, so a value the model invents is never accepted.

Settings: OLLAMA_URL (default http://localhost:11434), OLLAMA_MODEL (default llama3), OLLAMA_TIMEOUT.
"""
import threading

import requests
from django.conf import settings

# One request at a time: on a CPU-only machine parallel calls only make every call slower.
_lock = threading.Lock()


class OllamaError(Exception):
    """Ollama not running, model not installed, timeout or bad answer."""


def model_name():
    return getattr(settings, 'OLLAMA_MODEL', 'llama3')


def call_ollama(prompt):
    """Returns (parsed JSON dict or None, raw text). Raises OllamaError."""
    from library.services.mpn_verifier import _parse_json

    base = getattr(settings, 'OLLAMA_URL', 'http://localhost:11434').rstrip('/')
    body = {
        'model': model_name(),
        'messages': [{'role': 'user', 'content': prompt}],
        'format': 'json',          # Ollama constrains the answer to valid JSON
        'stream': False,
        'options': {'temperature': 0, 'num_ctx': 8192},
    }
    try:
        with _lock:
            resp = requests.post(f'{base}/api/chat', json=body, timeout=int(getattr(settings, 'OLLAMA_TIMEOUT', 180)))
    except requests.ConnectionError:
        raise OllamaError(f'Ollama not reachable at {base} - is it running?')
    except requests.Timeout:
        raise OllamaError('Ollama took too long to answer')
    except requests.RequestException as exc:
        raise OllamaError(f'Ollama request failed: {exc.__class__.__name__}')

    if resp.status_code == 404:
        raise OllamaError(f'Ollama model "{model_name()}" is not installed (run: ollama pull {model_name()})')
    if resp.status_code >= 400:
        raise OllamaError(f'Ollama error HTTP {resp.status_code}: {resp.text[:200]}')
    try:
        raw = (resp.json().get('message') or {}).get('content') or ''
    except ValueError:
        raise OllamaError('Ollama answer was not JSON')
    return _parse_json(raw), raw
