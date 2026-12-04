from __future__ import annotations

from ..video import narration_audio


class OfflineWavAdapter:
    """Writes silence of the requested length, so the timeline still works without a TTS provider."""

    def synthesize(self, text: str, path: str, milliseconds: int) -> str | None:
        size = (narration_audio.SAMPLE_RATE * milliseconds // 1000) * 2
        try:
            with open(path, 'wb') as handle:
                handle.write(narration_audio.wave(bytes(size)))
        except OSError as error:
            raise RuntimeError('Could not write fallback WAV.') from error
        return None
