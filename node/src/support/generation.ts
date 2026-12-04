import { postJson } from './net.ts';
import type { Job, TelemetryEvent } from './job.ts';

export const MAX_INPUT = 16384;

export interface GenerationResult {
  readonly jobId: string;
  readonly status: string;
  readonly error?: string | null;
  readonly warning?: string | null;
  readonly telemetry: TelemetryEvent[];
  readonly [key: string]: unknown;
}

/** Admit one VideoRequest to the TPF runtime and shape the result for the CLI and HTTP API. */
export async function submit(productJson: string, job: Job, engineUrl: string): Promise<GenerationResult> {
  if (Buffer.byteLength(productJson, 'utf8') > MAX_INPUT) {
    return { jobId: job.id, status: 'invalid', error: 'Product JSON exceeds 16 KiB.', telemetry: [] };
  }
  let execution: Record<string, unknown>;
  let result: Record<string, string>;
  try {
    execution = await postJson(engineUrl + '/runs', {
      tenantId: 'default',
      executionKey: job.id,
      payload: { jobId: job.id, productJson },
    }, {}, 240);
    if (execution.status !== 'SUCCEEDED' || execution.result === null || typeof execution.result !== 'object') {
      throw new Error('TPF did not return a successful VideoResult.');
    }
    result = execution.result as Record<string, string>;
  } catch {
    const telemetry = job.telemetry();
    const first = telemetry[0];
    const invalid = first?.errorCode === 'INVALID_PRODUCT';
    const last = telemetry.at(-1);
    const failure = last === undefined
      ? 'Video generation failed before Node stage telemetry was recorded. See the engine log.'
      : last.status === 'failed'
        ? `Video generation failed in ${last.stage}.`
        : `Video generation stopped after ${last.stage}. See the engine log.`;
    return {
      jobId: job.id, status: invalid ? 'invalid' : 'failed',
      error: invalid ? first.warning : failure,
      telemetry,
    };
  }
  const prefix = `/output/${job.id}/`;
  const video = result.video;
  const telemetry = job.telemetry();
  const warnings = [result.warning, ...telemetry.map((event) => event.warning)].filter((w): w is string => Boolean(w));
  return {
    jobId: job.id, status: result.status,
    videoUrl: video === '' ? null : prefix + video,
    videoPath: video === '' ? null : `output/${job.id}/${video}`,
    affiliateUrl: result.affiliateUrl,
    warning: warnings.length === 0 ? null : [...new Set(warnings)].join(' '),
    storyboardUrl: prefix + 'storyboard.json',
    captionsUrl: prefix + 'captions.srt',
    renderCommandUrl: prefix + 'render.sh',
    audioUrl: prefix + 'voiceover.wav',
    telemetryUrl: prefix + 'telemetry.jsonl',
    executionId: execution.executionId ?? null,
    slides: [1, 2, 3].map((i) => `${prefix}slide-${i}.png`),
    telemetry,
  };
}
