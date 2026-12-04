import json
from pathlib import Path

from ..settings import setting
from ..support.net import request


def synthesize_ollama(text: str, path: Path) -> None:
    base = setting('OLLAMA_TTS_BASE_URL', setting('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')).rstrip('/')
    audio = request(base + '/v1/audio/speech', json.dumps({
        'model': setting('OLLAMA_TTS_MODEL', 'phonon'),
        'voice': setting('OLLAMA_TTS_VOICE', 'Freya'),
        'input': text,
        'response_format': 'wav',
    }).encode('utf-8'), {'Content-Type': 'application/json', 'Accept': 'audio/wav'}, 15)
    if len(audio) <= 44 or audio[:4] != b'RIFF' or audio[8:12] != b'WAVE':
        raise RuntimeError('Ollama returned invalid WAV audio.')
    path.write_bytes(audio)
