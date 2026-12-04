// Command-line entry point: demo:run, demo:verify and serve.
import { randomBytes } from 'node:crypto';
import { existsSync, openSync, readdirSync, readFileSync, readSync, closeSync } from 'node:fs';
import { join } from 'node:path';
import { loadImage } from '@napi-rs/canvas';
import { PROJECT_ROOT, SHARED_ROOT, loadDotenv, setting } from './settings.ts';
import { MAX_INPUT, submit } from './support/generation.ts';
import type { GenerationResult } from './support/generation.ts';
import { Job } from './support/job.ts';
import { executable, run } from './support/process.ts';
import { Runtime } from './support/runtime.ts';

const USAGE = 'Usage: node bin/console.ts demo:run [product.json] | demo:verify | serve [host:port]';
const EXPECTED_STAGES = ['IngestAndValidateProductStep', 'FetchProductImagesQuery', 'PrepareProductArtworkCommand',
  'ValidateShortScriptStep', 'SynthesizeVoiceoverCommand', 'ComposeVerticalVideoCommand'];
const PIPELINE_STEPS = ['Ingest And Validate Product', 'Fetch Product Images', 'Prepare Product Artwork',
  'Generate Short Script', 'Validate Short Script', 'Synthesize Voiceover', 'Compose Vertical Video'];

function check(valid: boolean, message: string): void {
  if (!valid) {
    throw new Error(message);
  }
}

const same = (a: readonly unknown[], b: readonly unknown[]): boolean => JSON.stringify(a) === JSON.stringify(b);

function readCapped(path: string, limit: number): string {
  const handle = openSync(path, 'r');
  try {
    const buffer = Buffer.alloc(limit);
    const length = readSync(handle, buffer, 0, limit, 0);
    return buffer.subarray(0, length).toString('utf8');
  } finally {
    closeSync(handle);
  }
}

async function verify(job: Job, result: GenerationResult): Promise<void> {
  const telemetry = result.telemetry;
  check(same(telemetry.map((event) => event.stage), EXPECTED_STAGES) && telemetry.every((event) => event.status === 'completed'),
    'Expected six Node stages (around Tier-1 llm.query) to succeed in order.');
  const storyboard = JSON.parse(readFileSync(job.path('storyboard.json'), 'utf8')) as
    { discount: string; beats: { endMs: number }[] };
  check(storyboard.discount === 'SAVE 24%' && same(storyboard.beats.map((beat) => beat.endMs), [3000, 11000, 15000]),
    'Incorrect fixture discount or timeline.');
  for (const i of [1, 2, 3]) {
    const slide = await loadImage(readFileSync(job.path(`slide-${i}.png`)));
    check(slide.width === 1080 && slide.height === 1920, 'Unexpected slide dimensions.');
  }
  if (result.status === 'rendered') {
    const ffprobe = executable(setting('FFPROBE_BIN', 'ffprobe'));
    check(ffprobe !== null, 'ffprobe is required to verify an MP4.');
    const probe = JSON.parse(await run([ffprobe as string, '-v', 'error', '-show_streams', '-show_format', '-of', 'json',
      'video.mp4'], job.dir, 10)) as { streams: Record<string, string | number>[]; format: { duration: string } };
    const streams = Object.fromEntries(probe.streams.map((stream) => [stream.codec_type, stream]));
    check(streams.video?.codec_name === 'h264' && streams.video.width === 1080 && streams.video.height === 1920
      && streams.audio?.codec_name === 'aac' && Math.abs(Number(probe.format.duration) - 15.0) <= 0.1,
    'Unexpected MP4 codec, dimensions or duration.');
  } else if (executable(setting('FFMPEG_BIN', 'ffmpeg')) !== null) {
    throw new Error('FFmpeg is installed but rendering fell back to the storyboard.');
  } else {
    check(['voiceover.wav', 'captions.srt', 'render.sh'].every((name) => existsSync(job.path(name))), 'Incomplete storyboard.');
  }
  const replayDir = job.path('replay');
  const replays = existsSync(replayDir) ? readdirSync(replayDir).filter((name) => name.endsWith('.json')) : [];
  if (replays.length === 1) {
    const replay = JSON.parse(readFileSync(join(replayDir, replays[0]), 'utf8')) as {
      pipeline?: string; status?: string;
      topology?: { steps?: { step: string }[]; transitions?: { from: string; to: string }[] };
      events?: { step?: string; event?: string }[];
    };
    const transitions = replay.topology?.transitions ?? [];
    check(replay.pipeline === 'ProductVideo' && replay.status === 'completed'
      && same((replay.topology?.steps ?? []).map((step) => step.step), PIPELINE_STEPS)
      && same(transitions.map((edge) => edge.from), PIPELINE_STEPS.slice(0, -1))
      && same(transitions.map((edge) => edge.to), PIPELINE_STEPS.slice(1)),
    'Unexpected native replay status or topology.');
    const seen = new Set((replay.events ?? []).map((event) => `${event.step}|${event.event}`));
    for (const step of PIPELINE_STEPS) {
      check(['start', 'emit', 'success'].every((name) => seen.has(`${step}|${name}`)),
        `Native replay lacks start, emit, or success for ${step}.`);
    }
  } else if (existsSync(replayDir)) {
    throw new Error('Expected exactly one native TPF replay. See engine.log.');
  }
}

export async function main(argv: string[]): Promise<number> {
  const command = argv[0] ?? '';
  if (!['demo:run', 'demo:verify', 'serve'].includes(command)) {
    console.error(USAGE);
    return 2;
  }
  loadDotenv();
  const runtime = new Runtime();
  const shutdown = (code: number) => () => {
    void runtime.stop().finally(() => process.exit(code));
  };
  process.once('SIGTERM', shutdown(143));
  process.once('SIGINT', shutdown(130));
  try {
    if (command === 'serve') {
      const directory = join(PROJECT_ROOT, 'storage', 'runtime', randomBytes(8).toString('hex'));
      const listen = argv[1] ?? `127.0.0.1:${setting('PORT', '8080')}`;
      return await runtime.serve(await runtime.start(directory), listen, join(directory, 'web.log'));
    }
    const verifying = command === 'demo:verify';
    if (verifying) {
      process.env.LLM_DRIVER = 'mock';
      process.env.TTS_DRIVER = 'wav';
    }
    const fallback = join(SHARED_ROOT, 'fixtures', 'coffee-grinder.json');
    const source = verifying ? fallback : (argv[1] ?? fallback);
    let productJson: string;
    try {
      productJson = readCapped(source, MAX_INPUT + 1);
    } catch (error) {
      throw new Error('Could not read the product fixture.', { cause: error });
    }
    const job = new Job(randomBytes(16).toString('hex'));
    const result = await submit(productJson, job, await runtime.start(job.dir));
    await runtime.stop();
    for (const event of result.telemetry) {
      console.log(JSON.stringify(event));
    }
    job.write('result.json', JSON.stringify(result, null, 4));
    console.log(`Result: ${result.status}\nOutput: ${job.dir}`);
    if (result.error) {
      throw new Error(result.error);
    }
    if (result.status === 'storyboard') {
      console.log(result.warning);
      process.stdout.write(readFileSync(job.path('render.sh'), 'utf8'));
    }
    if (verifying) {
      await verify(job, result);
      console.log('PASS coffee-grinder-offline');
    }
    return 0;
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error));
    return 1;
  } finally {
    await runtime.stop();
  }
}
