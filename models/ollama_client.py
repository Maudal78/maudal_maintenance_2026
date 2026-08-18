# -*- coding: utf-8 -*-
"""Client HTTP minimo per Ollama (locale o remoto)."""
import json
import logging
import re
import urllib.error
import urllib.request

from odoo import _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


def _extract_assistant_text(parsed):
    """
    Estrae testo utile dalla risposta Ollama.
    I modelli tipo deepseek-r1 mettono spesso tutto in <think>…</think>
    o nel campo thinking, lasciando content vuoto.
    """
    message = parsed.get('message') or {}
    content = message.get('content') or ''
    thinking = (
        message.get('thinking')
        or message.get('reasoning')
        or parsed.get('thinking')
        or ''
    )

    # Rimuovi blocchi di ragionamento
    without_think = re.sub(
        r'<think>.*?</think>',
        '',
        content,
        flags=re.IGNORECASE | re.DOTALL,
    ).strip()
    without_think = re.sub(
        r'<reasoning>.*?</reasoning>',
        '',
        without_think,
        flags=re.IGNORECASE | re.DOTALL,
    ).strip()

    if without_think:
        return without_think, 'content'

    # A volte la risposta finale e' dopo l'ultimo </think>
    parts = re.split(r'</think\s*>', content, flags=re.IGNORECASE)
    if len(parts) > 1 and parts[-1].strip():
        return parts[-1].strip(), 'after_think'

    if thinking and str(thinking).strip():
        return str(thinking).strip(), 'thinking_field'

    # Solo ragionamento nei tag: recupera ultimo blocco
    blocks = re.findall(
        r'<think>(.*?)</think>',
        content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if blocks:
        return blocks[-1].strip(), 'think_block'

    return (content or '').strip(), 'raw'


def ollama_chat(base_url, model, messages, timeout=120, temperature=0.2):
    """
    Chiama POST {base_url}/api/chat (API Ollama nativa).
    :return: (testo, meta dict)
    """
    url = (base_url or '').rstrip('/') + '/api/chat'
    payload = {
        'model': model,
        'messages': messages,
        'stream': False,
        'options': {
            'temperature': temperature,
            'num_predict': 1024,
        },
    }
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=data,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode('utf-8', errors='replace')
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode('utf-8', errors='replace') if exc.fp else str(exc)
        _logger.exception('Ollama HTTP error')
        raise UserError(_(
            'Ollama ha restituito errore HTTP %(code)s.\n%(detail)s\n'
            'Verifica URL (%(url)s) e che il modello "%(model)s" sia scaricato '
            '(es. ollama pull %(model)s).'
        ) % {
            'code': exc.code,
            'detail': detail[:500],
            'url': url,
            'model': model,
        }) from exc
    except urllib.error.URLError as exc:
        _logger.exception('Ollama connection error')
        raise UserError(_(
            'Impossibile contattare Ollama su %(url)s.\n'
            'Avvia il server locale (es. `ollama serve`) e riprova.\nDettaglio: %(err)s'
        ) % {'url': url, 'err': exc.reason}) from exc
    except TimeoutError as exc:
        raise UserError(_(
            'Timeout verso Ollama (%s s). Aumenta il timeout in Impostazioni '
            'o usa un modello piu leggero.'
        ) % timeout) from exc

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise UserError(_('Risposta Ollama non JSON: %s') % body[:300]) from exc

    if parsed.get('error'):
        raise UserError(_('Ollama: %s') % parsed['error'])

    content, source = _extract_assistant_text(parsed)
    meta = {
        'source': source,
        'eval_count': parsed.get('eval_count'),
        'total_duration': parsed.get('total_duration'),
        'load_duration': parsed.get('load_duration'),
        'raw_len': len((parsed.get('message') or {}).get('content') or ''),
    }
    if not content:
        raise UserError(_(
            'Ollama ha restituito una risposta vuota (nessun testo utile).\n'
            'Modello: %s. Prova di nuovo o cambia modello in Impostazioni.'
        ) % model)
    return content, meta


def ollama_list_models(base_url, timeout=10):
    """GET /api/tags → lista nomi modelli disponibili."""
    url = (base_url or '').rstrip('/') + '/api/tags'
    req = urllib.request.Request(url, method='GET')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except Exception as exc:  # noqa: BLE001
        raise UserError(_('Test Ollama fallito su %s: %s') % (url, exc)) from exc
    models = data.get('models') or []
    return [m.get('name') for m in models if m.get('name')]
