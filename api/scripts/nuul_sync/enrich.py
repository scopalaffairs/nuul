"""Pi-side enrichment of synced conversations: message kind and title, derived from the raw source events."""
import re
from datetime import timezone

KINDS = ('human', 'assistant', 'thinking', 'tool_call', 'tool_result', 'system', 'internal', 'subagent')
STEP_KINDS = ('thinking', 'tool_call', 'tool_result', 'system', 'internal', 'subagent')

CLAUDE_CODE_PROVIDERS = ('claude_code', 'claude_cowork')
HARNESS_MARKERS = ('<system-reminder>', '<command-name>', '<command-message>',
                   '<local-command-', '<user-prompt-submit-hook>',
                   '<task-notification>', '<bash-input>', '<bash-stdout>', '<bash-stderr>', '<scheduled-task')
# '<external_co' and '<send_user_m' are cut short on purpose: only their start was seen.
CODEX_INJECTED_MARKERS = ('# AGENTS.md', '<environment_context>', '<user_instructions>',
                          '<permissions', '<external_co', '<send_user_m',
                          '<heartbeat>', '<external_browser_tabs>', '<in-app-browser-context')


def _dict(value):
    return value if isinstance(value, dict) else {}


def _blocks(content):
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _block_types(content):
    return {b['type'] for b in _blocks(content) if isinstance(b.get('type'), str)}


def _first_text(content):
    """The message text, or the first non-blank text block of a block list, stripped."""
    if isinstance(content, str):
        return content.strip()
    for block in _blocks(content):
        text = block.get('text')
        if isinstance(text, str) and text.strip():
            return text.strip()
    return ''


def _claude_code_kind(raw, role):
    if raw.get('type') == 'attachment':
        return 'system'
    message = raw.get('message')
    if not isinstance(message, dict):
        return 'system'
    content = message.get('content')
    types = _block_types(content)
    if role == 'user':
        if 'tool_result' in types:
            return 'tool_result'
        return 'system' if _first_text(content).startswith(HARNESS_MARKERS) else 'human'
    if role == 'assistant':
        if _first_text(content):
            return 'assistant'
        if 'tool_use' in types:
            return 'tool_call'
        if types & {'thinking', 'redacted_thinking'}:
            return 'thinking'
    return 'system'


def _codex_kind(raw):
    payload = _dict(raw.get('payload'))
    payload_type = payload.get('type')
    if not isinstance(payload_type, str):
        return 'system'
    if payload_type == 'message':
        who = payload.get('role')
        if who == 'user':
            injected = _first_text(payload.get('content')).startswith(CODEX_INJECTED_MARKERS)
            return 'system' if injected else 'human'
        return 'assistant' if who == 'assistant' else 'system'
    if payload_type == 'reasoning':
        return 'thinking'
    if payload_type.endswith('_output'):
        return 'tool_result'
    if payload_type.endswith('_call'):
        return 'tool_call'
    return 'system'


def classify_kind(provider, raw, role, internal=False):
    """Return (kind, agent_id) for one message; agent_id is set only for 'subagent'.

    Rules apply in this order, first match wins:
      1. Claude Code/Cowork event with isSidechain true -> subagent (never human, whatever its content).
      2. internal flag or an api-request-blob event -> internal.
      3. Per provider: Claude Code/Cowork by event type and content blocks, Codex by payload type,
         everything else (web providers) by role; ChatGPT thoughts and tool calls are steps.
    Anything unrecognised is 'system'. Never raises, never returns a kind outside KINDS.
    """
    raw = _dict(raw)
    claude_code = provider in CLAUDE_CODE_PROVIDERS
    if claude_code and raw.get('isSidechain') is True:
        agent_id = raw.get('agentId')
        return 'subagent', agent_id if isinstance(agent_id, str) else None
    if internal or raw.get('type') == 'api-request-blob':
        return 'internal', None
    if claude_code:
        return _claude_code_kind(raw, role), None
    if provider == 'codex':
        return _codex_kind(raw), None
    if provider == 'chatgpt' and role == 'assistant':
        if _dict(raw.get('content')).get('content_type') in ('thoughts', 'reasoning_recap'):
            return 'thinking', None
        if raw.get('recipient') not in (None, 'all'):
            return 'tool_call', None
    if role == 'user':
        return 'human', None
    return ('assistant' if role == 'assistant' else 'system'), None


# --- Conversation titles ---------------------------------------------------------------------

TITLE_RANK = {'custom-title': 5, 'agent-name': 4, 'ai-title': 3, 'first-human': 2, 'fallback': 1}
TITLE_LIMIT = 80
COMPACTION_PREFIX = 'This session is being continued from a previous conversation'
# Source event type -> the key that carries its text. These events are not messages; they live in envelope['raw'].
TITLE_EVENT_KEYS = {'custom-title': 'customTitle', 'agent-name': 'agentName', 'ai-title': 'aiTitle'}
# Providers whose envelope title is just the working directory. chatgpt/claude carry the source's own title.
PATH_TITLED_PROVIDERS = CLAUDE_CODE_PROVIDERS + ('codex',)

_PASTE_RE = re.compile(r'<pasted_content\b[^>]*>.*?(?:</pasted_content>|\Z)', re.I | re.S)  # unterminated: to the end
_ATTACHMENT_RE = re.compile(r'\[(?:Image|Attachment)\b[^\]]*\]', re.I)
_TAG_RE = re.compile(r'</?[A-Za-z][\w:-]*(?:\s[^<>]*)?/?>')
_CONTROL_RE = re.compile(r'[\x00-\x1f\x7f]+')
_LEADING_MARKS_RE = re.compile(r'^(?:[#>*\-]+\s+)+')
_SENTENCE_BREAK_RE = re.compile(r'(?<=[.!?])\s+(?=[A-ZÄÖÜ0-9"\'(\[])')
_ENUMERATOR_RE = re.compile(r'^\d+\.$')  # "1."
_INITIALS_RE = re.compile(r'^(?:[^\W\d_]\.)+$')  # "B.", "z.B.", "e.g."
# Titles and abbreviations that a capitalised word follows inside one sentence. "etc." and "usw." are left out:
# they usually end a sentence.
_ABBREVIATIONS = frozenset({'dr', 'prof', 'nr', 'hr', 'fr', 'mr', 'mrs', 'ms', 'st',
                            'bzw', 'ca', 'vs', 'vgl', 'ggf', 'evtl', 'inkl', 'bsp'})


def _first_sentence(text):
    """Text up to the first sentence end whose last word is not an enumerator, initial or known abbreviation.

    No such end: the whole text.
    """
    for match in _SENTENCE_BREAK_RE.finditer(text):
        head = text[:match.start()]
        word = head.rsplit(' ', 1)[-1]
        abbreviation = word.endswith('.') and word[:-1].lower() in _ABBREVIATIONS
        if not (abbreviation or _ENUMERATOR_RE.match(word) or _INITIALS_RE.match(word)):
            return head
    return text


def _clean(text, limit, first_sentence):
    if not isinstance(text, str) or limit < 1:
        return ''
    text = text.encode('utf-8', 'ignore').decode('utf-8')  # lone surrogates cannot be stored
    text = _PASTE_RE.sub(' ', text)
    text = _ATTACHMENT_RE.sub(' ', text)
    text = _TAG_RE.sub(' ', text)
    text = _CONTROL_RE.sub(' ', text)  # NUL cannot be stored in Postgres text; newlines and tabs become spaces
    text = ' '.join(text.split())
    text = _LEADING_MARKS_RE.sub('', text).replace('`', '').replace('**', '')
    if first_sentence:
        text = _first_sentence(text)
    text = text.strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def clean_title(text, limit=TITLE_LIMIT):
    """One line, at most `limit` characters: markup, [Image: ...] and <pasted_content> wrappers removed,
    first sentence only, whitespace collapsed, cut with an ellipsis. '' when nothing usable is left."""
    return _clean(text, limit, first_sentence=True)


def _moment(value):
    """UTC datetime of a source timestamp, or None when absent or unparseable.

    ingest.timestamp answers 'now' for blank or odd values and raises on bad strings; neither is a message time.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, str)) or (isinstance(value, str) and not value.strip()):
        return None
    from .ingest import timestamp  # lazy: ingest imports this module at top level
    try:
        moment = timestamp(value)
    except (ValueError, TypeError, OverflowError, OSError):
        return None
    return moment.astimezone(timezone.utc) if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _relayed_harness_text(message):
    """True for a user turn the harness wrote, not the person: a compaction summary or a meta event."""
    raw = _dict(message.get('raw'))
    if raw.get('isCompactSummary') or raw.get('isMeta'):
        return True
    content = message.get('content')
    return isinstance(content, str) and content.lstrip().startswith(COMPACTION_PREFIX)


def _candidate(source, text, recency):
    return {'source': source, 'text': text, 'rank': TITLE_RANK[source], 'recency': recency}


def _fallback_text(envelope):
    """'<project folder> · YYYY-MM-DD' (UTC date of created_at). No parseable date: the folder alone, never today's date."""
    moment = _moment(envelope.get('created_at'))
    suffix = f' · {moment.date().isoformat()}' if moment else ''
    title = envelope.get('title')
    folder = re.split(r'[\\/]+', title.strip().rstrip('/\\'))[-1] if isinstance(title, str) else ''
    room = TITLE_LIMIT - len(suffix)
    folder = (_clean(folder, room, False) or _clean(str(envelope.get('source_id') or ''), room, False) or 'conversation')
    return folder + suffix


def title_candidates(envelope):
    """Title candidates of one archive file (envelope), best first: one per source, last in file order, plus a fallback.

    Main-thread events only: a pure subagent file (every message classified 'subagent') yields only the fallback, and
    title events flagged isSidechain are skipped. Unusable (blank, non-text) title events are ignored, so an earlier
    usable one still counts. `recency` is the epoch seconds of the newest message in this file, 0.0 if none has a
    usable timestamp. Does not mutate the envelope.
    """
    envelope = _dict(envelope)
    provider = envelope.get('provider')
    messages = envelope.get('messages')
    messages = [m for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []
    moments = [t for t in (_moment(m.get('created_at')) for m in messages) if t]
    recency = max(moments).timestamp() if moments else 0.0
    if provider not in PATH_TITLED_PROVIDERS:
        title = envelope.get('title')
        own = title if isinstance(title, str) and title.strip() else str(envelope.get('source_id') or 'conversation')
        return [_candidate('fallback', own, recency)]  # the source's own title, kept verbatim

    kinds = [classify_kind(provider, m.get('raw'), m.get('role'), internal=bool(m.get('internal')))[0] for m in messages]
    subagent_file = bool(kinds) and all(kind == 'subagent' for kind in kinds)
    found = {}
    raw = envelope.get('raw')
    if provider in CLAUDE_CODE_PROVIDERS and not subagent_file and isinstance(raw, list):
        for event in raw:
            if not isinstance(event, dict) or event.get('isSidechain') is True:
                continue
            key = TITLE_EVENT_KEYS.get(event.get('type'))
            text = _clean(event.get(key), TITLE_LIMIT, False) if key else ''
            if text:
                found[event['type']] = text
    if not subagent_file:
        for message, kind in zip(messages, kinds):
            human = kind == 'human' and not _relayed_harness_text(message)
            text = clean_title(message.get('content')) if human else ''
            if text:  # an empty first turn (image only, paste only) is skipped in favour of the next human turn
                found['first-human'] = text
                break
    found['fallback'] = _fallback_text(envelope)
    return [_candidate(source, found[source], recency) for source in sorted(found, key=TITLE_RANK.get, reverse=True)]


def best_candidate(candidates):
    """The candidate with the highest (rank, recency), or None for an empty list."""
    return max(candidates, key=lambda c: (c['rank'], c['recency']), default=None)


def resolve_title(current_title, nuul_title, legacy_title, candidate):
    """Decide whether `candidate` replaces the stored title. Returns {'title', 'nuul_title'} or None for no change.

    A title is automatic when meta['nuul_title'] names an automatic source, or when no nuul_title exists yet and the
    current title is still the legacy one (None, '' or legacy_title). Anything else is manual and never touched.
    An automatic title is replaced by a higher rank, or by the same rank with different text and equal or newer
    recency. `previous` keeps the legacy title through every replacement. The stored nuul_title also records `title`,
    the exact text the sync wrote: if it has that key and the current title differs, a person renamed it, so it is
    never replaced. A nuul_title without `title` (older code) cannot tell and keeps the rules above.
    """
    text = candidate.get('text') if isinstance(candidate, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None
    if nuul_title is None:
        if current_title not in (None, '', legacy_title):
            return None
        stored_rank, stored_recency, previous = 0, float('-inf'), legacy_title
    else:
        stored = _dict(nuul_title)
        source = stored.get('source')
        stored_rank = TITLE_RANK.get(source) if isinstance(source, str) else None
        if stored_rank is None:
            return None  # provenance we do not recognise: treat as manual
        if 'title' in stored and current_title != stored['title']:
            return None  # renamed by hand after the sync wrote it
        recency = stored.get('recency')
        stored_recency = recency if isinstance(recency, (int, float)) and not isinstance(recency, bool) else float('-inf')
        previous = stored.get('previous', legacy_title)
    higher = candidate['rank'] > stored_rank
    newer = candidate['rank'] == stored_rank and text != current_title and candidate['recency'] >= stored_recency
    if not (higher or newer):
        return None
    return {'title': text, 'nuul_title': {'source': candidate['source'], 'previous': previous,
                                          'recency': candidate['recency'], 'title': text}}


# --- One call for ingest and the backfill -----------------------------------------------------

def enrich_envelope(envelope):
    """Everything derived from one archive file: {'kinds': {source_id: (kind, agent_id)}, 'candidates': [...]}.

    Pure: the envelope is not mutated, so archive bytes stay exactly as received. Message `internal` flags (set by
    upgrade_internal) are honoured. Kinds are computed for every provider (web providers map by role).
    """
    envelope = _dict(envelope)
    provider = envelope.get('provider')
    messages = envelope.get('messages')
    messages = [m for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []
    kinds = {m['source_id']: classify_kind(provider, m.get('raw'), m.get('role'), internal=bool(m.get('internal')))
             for m in messages if 'source_id' in m}
    return {'kinds': kinds, 'candidates': title_candidates(envelope)}
