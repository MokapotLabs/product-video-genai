import { writeFileSync } from 'node:fs';
import { setting } from '../settings.ts';
import { request } from '../support/net.ts';

export async function synthesizeOllama(text: string, path: string): Promise<void> {
  const base = setting('OLLAMA_TTS_BASE_URL', setting('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')).replace(/\/+$/, '');
  const audio = await request(base + '/v1/audio/speech', JSON.stringify({
    model: setting('OLLAMA_TTS_MODEL', 'phonon'),
    voice: setting('OLLAMA_TTS_VOICE', 'Freya'),
    input: text,
    response_format: 'wav',
  }), { 'Content-Type': 'application/json', Accept: 'audio/wav' }, 15);
  if (audio.length <= 44 || audio.toString('ascii', 0, 4) !== 'RIFF' || audio.toString('ascii', 8, 12) !== 'WAVE') {
    throw new Error('Ollama returned invalid WAV audio.');
  }
  writeFileSync(path, audio);
}
