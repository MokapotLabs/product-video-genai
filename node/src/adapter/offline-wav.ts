import { writeFileSync } from 'node:fs';
import { SAMPLE_RATE, wave } from '../video/narration-audio.ts';

/** Writes silence of the requested length, so the timeline still works without a TTS provider. */
export function writeSilentWav(path: string, milliseconds: number): void {
  const size = Math.floor(SAMPLE_RATE * milliseconds / 1000) * 2;
  try {
    writeFileSync(path, wave(Buffer.alloc(size)));
  } catch (error) {
    throw new Error('Could not write fallback WAV.', { cause: error });
  }
}
