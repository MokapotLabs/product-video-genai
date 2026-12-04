from __future__ import annotations

from generated import types as t

from ..adapter.mock_script import MockScriptAdapter
from ..adapter.script_format import validate_beats
from ..support.telemetry import StageTelemetry


class ValidateShortScriptStep:
    """Pure domain checks for the script that TPF's built-in llm.query step returned.

    Enforces beat count, spoken word limits, punctuation and caption lengths, and falls back to a
    deterministic script when a model drifts. No network calls, no disk I/O and no credentials.
    """

    def __call__(self, scripted: t.ScriptedProduct, event: StageTelemetry | None = None) -> t.ScriptedProduct:
        try:
            beats = validate_beats(scripted.beats)
            if event is not None:
                event.adapter = 'tpf-llm-query'
        except RuntimeError as error:
            if event is not None:
                event.adapter = 'mock-fallback'
                event.warning = ('Model script did not meet formatting rules; fell back to the sample script. '
                                 + str(error))
            beats = MockScriptAdapter().generate(scripted.prepared.product)
        return t.ScriptedProduct(prepared=scripted.prepared, beats=tuple(beats))
