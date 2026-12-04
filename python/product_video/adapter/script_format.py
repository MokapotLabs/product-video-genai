from __future__ import annotations

import json
import re
from typing import Any, Sequence

from generated import types as t

_CONTROL = re.compile(r'[\x00-\x1F\x7F]')
_ENDS_SENTENCE = re.compile(r'(?<!\.)[.!?]\Z')
_PHP_TRIM = ' \t\n\r\0\x0b'
_NARRATION_BYTES = (100, 175, 115)
_NARRATION_WORDS = (8, 21, 10)


def validate_beats(beats: Sequence[Any]) -> list[t.ScriptBeat]:
    """Validate canonical ScriptBeat values produced by TPF's Tier-1 llm.query connector."""
    if not isinstance(beats, (list, tuple)) or len(beats) != 3:
        raise RuntimeError('Invalid script beats.')
    normalized = []
    for index, beat in enumerate(beats):
        if not isinstance(beat, t.ScriptBeat):
            raise RuntimeError('Invalid script beats.')
        _assert_beat(beat.narration, beat.caption, index)
        normalized.append(t.ScriptBeat(narration=beat.narration.strip(_PHP_TRIM), caption=beat.caption.strip(_PHP_TRIM)))
    return normalized


def decode(raw: Any) -> list[t.ScriptBeat]:
    script = json.loads(raw) if isinstance(raw, str) else None
    beats = script.get('beats') if isinstance(script, dict) else None
    if not isinstance(script, dict) or list(script) != ['beats'] or not isinstance(beats, list) or len(beats) != 3:
        raise RuntimeError('Invalid script beats.')
    parsed = []
    for index, beat in enumerate(beats):
        if not isinstance(beat, dict) or len(beat) != 2:
            raise RuntimeError('Invalid script beat text.')
        _assert_beat(beat.get('narration'), beat.get('caption'), index)
        parsed.append(t.ScriptBeat(narration=beat['narration'].strip(_PHP_TRIM), caption=beat['caption'].strip(_PHP_TRIM)))
    return parsed


def _assert_beat(narration: Any, caption: Any, index: int) -> None:
    if (not _line(narration, _NARRATION_BYTES[index])
            or not _ENDS_SENTENCE.search(narration.strip(_PHP_TRIM))
            or not _line(caption, 64)
            or len(narration.split()) > _NARRATION_WORDS[index]):
        raise RuntimeError('Invalid script beat text.')


def _line(value: Any, limit: int) -> bool:
    return (isinstance(value, str) and value.strip(_PHP_TRIM) != ''
            and len(value.encode('utf-8')) <= limit and not _CONTROL.search(value))
