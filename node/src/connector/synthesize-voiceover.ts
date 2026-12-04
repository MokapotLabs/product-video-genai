import { readFileSync, rmSync } from 'node:fs';
import type { ScriptedProduct, TimedBeat, VoicedProduct } from '../../generated/types.ts';
import { ElevenLabsAdapter } from '../adapter/elevenlabs.ts';
import { synthesizeOllama } from '../adapter/ollama-voiceover.ts';
import { writeSilentWav } from '../adapter/offline-wav.ts';
import { setting } from '../settings.ts';
import { Job } from '../support/job.ts';
import { executable, run } from '../support/process.ts';
import type { StageTelemetry } from '../support/telemetry.ts';
import { BYTES_PER_MILLISECOND, SAMPLE_RATE, editBeat, wave } from '../video/narration-audio.ts';

const BEAT_MS = [3000, 8000, 4000];

async function narrate(scripted: ScriptedProduct, job: Job, event: StageTelemetry,
  driver: 'ollama' | 'elevenlabs', key: string, ffmpeg: string): Promise<number[]> {
  const adapter = driver === 'elevenlabs' ? new ElevenLabsAdapter(key, setting('ELEVENLABS_VOICE_ID', '21m00Tcm4TlvDq8ikWAM'),
    setting('ELEVENLABS_MODEL', 'eleven_v4')) : null;
  const hits: string[] = [];
  const durations: number[] = [];
  const narration: Buffer[] = [];
  const lastBeat = scripted.beats.length - 1;
  for (const [i, beat] of scripted.beats.entries()) {
    const clip = job.path(`beat-${i}.${adapter === null ? 'wav' : 'mp3'}`);
    if (adapter === null) {
      await synthesizeOllama(beat.narration, clip);
    } else {
      hits.push(await adapter.synthesize(beat.narration, clip));
      event.cache = new Set(hits).size === 1 ? hits[0] : 'mixed';
    }
    const pcmPath = job.path(`beat-${i}.pcm`);
    let pcm: Buffer;
    try {
      await run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', clip,
        '-vn', '-ac', '1', '-ar', String(SAMPLE_RATE), '-f', 's16le', pcmPath], job.dir, 8, job.path('voiceover-ffmpeg.log'));
      pcm = readFileSync(pcmPath).subarray(0, 60 * SAMPLE_RATE * 2 + 1);
    } catch (error) {
      throw new Error('FFmpeg could not decode the narration clip.', { cause: error });
    } finally {
      rmSync(pcmPath, { force: true });
    }
    const edited = editBeat(pcm, i === lastBeat);
    narration.push(edited);
    durations.push(Math.round(edited.length / BYTES_PER_MILLISECOND));
  }
  job.write('voiceover.wav', wave(Buffer.concat(narration)));
  event.adapter = driver;
  return durations;
}

export async function synthesizeVoiceover(scripted: ScriptedProduct, event: StageTelemetry, key: string): Promise<VoicedProduct> {
  const job = new Job(scripted.prepared.product.jobId);
  const driver = setting('TTS_DRIVER', 'elevenlabs');
  if (driver !== 'elevenlabs' && driver !== 'ollama' && driver !== 'wav') {
    throw new Error('Unknown TTS_DRIVER.');
  }
  const ffmpeg = executable(setting('FFMPEG_BIN', 'ffmpeg'));
  let durations: number[] | null = null;
  if (driver !== 'wav') {
    if (driver === 'elevenlabs' && key === '') {
      event.warning = 'Voiceover unavailable. Set an ElevenLabs API key with Text to Speech access.';
    } else if (ffmpeg === null) {
      event.warning = 'Voiceover unavailable. FFmpeg is required to assemble the narration.';
    } else {
      try {
        durations = await narrate(scripted, job, event, driver, key, ffmpeg);
      } catch (error) {
        event.warning = `Voiceover unavailable. ${error instanceof Error ? error.message : error}`;
      }
    }
  }
  if (durations === null) {
    event.adapter = 'silent-wav';
    if (event.warning !== null) {
      event.warning += ' The video uses captions without narration.';
    }
    durations = BEAT_MS;
    writeSilentWav(job.path('voiceover.wav'), durations.reduce((sum, ms) => sum + ms, 0));
  }
  const beats: TimedBeat[] = [];
  let start = 0;
  for (const [index, beat] of scripted.beats.entries()) {
    const end = start + durations[index];
    beats.push({ narration: beat.narration, caption: beat.caption, startMs: start, endMs: end });
    start = end;
  }
  return { prepared: scripted.prepared, audio: 'voiceover.wav', beats };
}
