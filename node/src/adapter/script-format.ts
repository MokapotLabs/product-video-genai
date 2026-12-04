import type { ScriptBeat } from '../../generated/types.ts';

const CONTROL = /[\x00-\x1F\x7F]/;
const ENDS_SENTENCE = /(?<!\.)[.!?]$/;
const PHP_TRIM = /^[ \t\n\r\0\x0B]+|[ \t\n\r\0\x0B]+$/g;
const NARRATION_BYTES = [100, 175, 115];
const NARRATION_WORDS = [8, 21, 10];

const trim = (value: string): string => value.replace(PHP_TRIM, '');

function line(value: unknown, max: number): value is string {
  return typeof value === 'string' && trim(value) !== '' && Buffer.byteLength(value) <= max && !CONTROL.test(value);
}

function assertBeat(narration: unknown, caption: unknown, index: number): asserts narration is string {
  if (!line(narration, NARRATION_BYTES[index])
    || !ENDS_SENTENCE.test(trim(narration))
    || !line(caption, 64)
    || trim(narration).split(/\s+/).length > NARRATION_WORDS[index]) {
    throw new Error('Invalid script beat text.');
  }
}

/** Validate canonical ScriptBeat values produced by TPF's Tier-1 llm.query connector. */
export function validateBeats(beats: readonly ScriptBeat[]): ScriptBeat[] {
  if (!Array.isArray(beats) || beats.length !== 3) {
    throw new Error('Invalid script beats.');
  }
  return beats.map((beat, index) => {
    if (beat === null || typeof beat !== 'object') {
      throw new Error('Invalid script beats.');
    }
    assertBeat(beat.narration, beat.caption, index);
    return { narration: trim(beat.narration), caption: trim(beat.caption) };
  });
}

export function decode(raw: unknown): ScriptBeat[] {
  const script: unknown = typeof raw === 'string' ? JSON.parse(raw) : null;
  const beats = script !== null && typeof script === 'object' ? (script as Record<string, unknown>).beats : undefined;
  if (script === null || typeof script !== 'object' || Object.keys(script).join() !== 'beats'
    || !Array.isArray(beats) || beats.length !== 3) {
    throw new Error('Invalid script beats.');
  }
  return beats.map((beat: unknown, index) => {
    if (beat === null || typeof beat !== 'object' || Object.keys(beat).length !== 2) {
      throw new Error('Invalid script beat text.');
    }
    const { narration, caption } = beat as Record<string, unknown>;
    assertBeat(narration, caption, index);
    return { narration: trim(narration), caption: trim(caption as string) };
  });
}
