from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
from urllib.parse import quote

from ..settings import PROJECT_ROOT
from ..support import net

_REASONS = {
    401: 'Check the API key and its Text to Speech permission.',
    403: 'Check the API key and its Text to Speech permission.',
    404: 'Check the configured voice ID and model.',
    429: 'Check remaining credits and provider rate limits.',
}


class ElevenLabsAdapter:
    """Text to speech with a content-addressed cache, so re-runs never pay twice for one line."""

    def __init__(self, key: str, voice: str, model: str) -> None:
        self._key = key
        self._voice = voice
        self._model = model

    def synthesize(self, text: str, path: str, milliseconds: int) -> str | None:
        directory = PROJECT_ROOT / 'storage' / 'cache' / 'tts'
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise RuntimeError('Could not initialize TTS cache.') from error
        cache = directory / (hashlib.sha256((self._voice + self._model + text).encode('utf-8')).hexdigest() + '.mp3')
        try:
            lock = open(str(cache) + '.lock', 'a')
        except OSError as error:
            raise RuntimeError('Could not open the TTS cache lock. Check that the app can write to storage/cache/tts.') from error
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            hit = cache.is_file() and cache.stat().st_size > 0
            if not hit:
                try:
                    audio = net.request(
                        f'https://api.elevenlabs.io/v1/text-to-speech/{quote(self._voice, safe="")}?output_format=mp3_44100_128',
                        json.dumps({'text': text, 'model_id': self._model}).encode('utf-8'),
                        {'Content-Type': 'application/json', 'Accept': 'audio/mpeg', 'xi-api-key': self._key}, 18)
                except net.HttpError as error:
                    reason = _REASONS.get(error.status, '')
                    raise RuntimeError(f'ElevenLabs: {error} {reason}'.strip()) from error
                if not audio.startswith(b'ID3') and not (len(audio) > 1 and audio[0] == 0xFF and audio[1] >= 0xE0):
                    raise RuntimeError('ElevenLabs returned invalid audio.')
                temporary = str(cache) + '.tmp'
                try:
                    with open(temporary, 'wb') as handle:
                        handle.write(audio)
                    os.replace(temporary, cache)
                except OSError as error:
                    raise RuntimeError('Could not save cached audio.') from error
            try:
                shutil.copyfile(cache, path)
            except OSError as error:
                raise RuntimeError('Could not copy cached audio.') from error
            return 'hit' if hit else 'miss'
