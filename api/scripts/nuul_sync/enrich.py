"""Pi-side enrichment of synced conversations: message kind, derived from the raw source event."""

KINDS = ('human', 'assistant', 'thinking', 'tool_call', 'tool_result', 'system', 'internal', 'subagent')
STEP_KINDS = ('thinking', 'tool_call', 'tool_result', 'system', 'internal', 'subagent')

CLAUDE_CODE_PROVIDERS = ('claude_code', 'claude_cowork')
HARNESS_MARKERS = ('<system-reminder>', '<command-name>', '<command-message>',
                   '<local-command-', '<user-prompt-submit-hook>')
# '<external_co' and '<send_user_m' are cut short on purpose: only their start was seen.
CODEX_INJECTED_MARKERS = ('# AGENTS.md', '<environment_context>', '<user_instructions>',
                          '<permissions', '<external_co', '<send_user_m')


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
         everything else (web providers) by role.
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
    if role == 'user':
        return 'human', None
    return ('assistant' if role == 'assistant' else 'system'), None
