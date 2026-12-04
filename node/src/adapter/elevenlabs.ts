import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { PROJECT_ROOT } from '../settings.ts';
import { HttpError, request } from '../support/net.ts';

const REASONS: Readonly<Record<number, string>> = {
  401: 'Check the API key and its Text to Speech permission.',
  403: 'Check the API key and its Text to Speech permission.',
  404: 'Check the configured voice ID and model.',
  429: 'Check remaining credits and provider rate limits.',
};

// One synthesis per cache entry at a time inside this host process.
const inFlight = new Map<string, Promise<unknown>>();

/** Text to speech with a content-addressed cache, so re-runs never pay twice for one line. */
export class ElevenLabsAdapter {
  readonly #key: string;
  readonly #voice: string;
  readonly #model: string;

  constructor(key: string, voice: string, model: string) {
    this.#key = key;
    this.#voice = voice;
    this.#model = model;
  }

  async synthesize(text: string, path: string): Promise<'hit' | 'miss'> {
    const dir = join(PROJECT_ROOT, 'storage', 'cache', 'tts');
    try {
      mkdirSync(dir, { recursive: true });
    } catch (error) {
      throw new Error('Could not initialize TTS cache.', { cause: error });
    }
    const cache = join(dir, createHash('sha256').update(this.#voice + this.#model + text).digest('hex') + '.mp3');
    while (inFlight.has(cache)) {
      await inFlight.get(cache)?.catch(() => undefined);
    }
    const work = this.#fill(cache, text, path);
    inFlight.set(cache, work);
    try {
      return await work;
    } finally {
      inFlight.delete(cache);
    }
  }

  async #fill(cache: string, text: string, path: string): Promise<'hit' | 'miss'> {
    const hit = existsSync(cache) && statSync(cache).size > 0;
    if (!hit) {
      let audio: Buffer;
      try {
        audio = await request(
          `https://api.elevenlabs.io/v1/text-to-speech/${encodeURIComponent(this.#voice)}?output_format=mp3_44100_128`,
          JSON.stringify({ text, model_id: this.#model }),
          { 'Content-Type': 'application/json', Accept: 'audio/mpeg', 'xi-api-key': this.#key }, 18);
      } catch (error) {
        const reason = error instanceof HttpError ? REASONS[error.status] ?? '' : '';
        throw new Error(`ElevenLabs: ${error instanceof Error ? error.message : error} ${reason}`.trim(), { cause: error });
      }
      const mp3Frame = audio.length > 1 && audio[0] === 0xff && audio[1] >= 0xe0;
      if (audio.subarray(0, 3).toString('latin1') !== 'ID3' && !mp3Frame) {
        throw new Error('ElevenLabs returned invalid audio.');
      }
      const temporary = `${cache}.${process.pid}.tmp`;
      try {
        writeFileSync(temporary, audio);
        renameSync(temporary, cache);
      } catch (error) {
        throw new Error('Could not save cached audio.', { cause: error });
      }
    }
    try {
      copyFileSync(cache, path);
    } catch (error) {
      throw new Error('Could not copy cached audio.', { cause: error });
    }
    return hit ? 'hit' : 'miss';
  }
}
