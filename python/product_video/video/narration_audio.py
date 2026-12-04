"""Trim and pace 16-bit mono narration so each beat lands on whole video frames."""
from __future__ import annotations

import struct
import sys
from array import array

SAMPLE_RATE = 44100
BYTES_PER_MILLISECOND = 88.2
_WINDOW_BYTES = 882  # 10 ms of 16-bit mono audio.
_QUIET_POWER = 22500  # RMS approximately -47 dBFS.


def edit_beat(pcm: bytes, last: bool) -> bytes:
    size = len(pcm)
    if size == 0 or size % 2 != 0 or size > 60 * SAMPLE_RATE * 2:
        raise RuntimeError('Unexpected narration clip size.')
    first_speech = 0
    while first_speech < size and _quiet(pcm, first_speech, min(_WINDOW_BYTES, size - first_speech)):
        first_speech += _WINDOW_BYTES
    if first_speech >= size:
        raise RuntimeError('ElevenLabs returned a silent narration clip.')
    speech_end = size
    while speech_end - first_speech > _WINDOW_BYTES and _quiet(pcm, speech_end - _WINDOW_BYTES, _WINDOW_BYTES):
        speech_end -= _WINDOW_BYTES

    # Keep a little room around breaths and word endings.
    start = max(0, first_speech - 4 * _WINDOW_BYTES)
    end = min(size, speech_end + 7 * _WINDOW_BYTES)
    speech = pcm[start:end]
    with_pause = len(speech) + (26 if last else 9) * _WINDOW_BYTES
    beat_unit = 10 * _WINDOW_BYTES  # 100 ms is exactly three frames at 30 fps.
    padded_size = (with_pause + beat_unit - 1) // beat_unit * beat_unit
    return speech + bytes(padded_size - len(speech))


def wave(pcm: bytes) -> bytes:
    size = len(pcm)
    header = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', size + 36, b'WAVE', b'fmt ', 16,
                         1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16, b'data', size)
    return header + pcm


def _quiet(pcm: bytes, offset: int, length: int) -> bool:
    samples = array('h', pcm[offset:offset + length])
    if sys.byteorder == 'big':
        samples.byteswap()
    power = sum(sample * sample for sample in samples)
    return power < _QUIET_POWER * (length // 2)
