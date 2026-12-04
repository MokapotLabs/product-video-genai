import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { CommandConnectorOutcome, ConnectorHandlers, FunctionContext, QueryConnectorOutcome } from '../../generated/types.ts';
import { PROJECT_ROOT } from '../settings.ts';
import { Job } from '../support/job.ts';
import { StageTelemetry } from '../support/telemetry.ts';
import { composeVideo } from './compose-video.ts';
import { prepareArtwork } from './prepare-artwork.ts';
import { productImageQuery } from './product-image-query.ts';
import { synthesizeVoiceover } from './synthesize-voiceover.ts';

interface ManifestStep {
  readonly stepId: string;
  readonly stepIndex: number;
  readonly connectorOperation?: string;
  readonly connectorProvider?: string;
}

/** The four Tier-2 media connectors. Each outcome tells TPF whether to continue, retry or stop. */
export function videoConnectors(enabled: boolean): ConnectorHandlers {
  const steps = new Map<string, FunctionContext>();
  if (enabled) {
    const manifest = JSON.parse(readFileSync(join(PROJECT_ROOT, 'generated/META-INF/pipeline/polyglot-manifest.json'), 'utf8')) as
      { steps: ManifestStep[] };
    for (const step of manifest.steps) {
      if (step.connectorOperation !== undefined && step.connectorProvider === 'polyglot.connector') {
        steps.set(step.connectorOperation, { stepId: step.stepId, stepIndex: step.stepIndex });
      }
    }
  }

  async function staged<T>(stage: string, operation: string, jobId: string,
    work: (event: StageTelemetry) => Promise<T>): Promise<{ ok: true; payload: T } | { ok: false; code: string }> {
    if (!enabled) {
      return { ok: false, code: 'wrong-host' };
    }
    try {
      const context = steps.get(operation);
      if (context === undefined) {
        throw new Error(`Unknown connector operation ${operation}`);
      }
      return { ok: true, payload: await StageTelemetry.run(stage, context, new Job(jobId), work) };
    } catch (failure) {
      console.error(`Connector ${operation} failed for job ${jobId} (${failure instanceof Error ? failure.message : failure})`);
      return { ok: false, code: `${operation}-failed` };
    }
  }

  async function query<T>(stage: string, operation: string, jobId: string,
    work: (event: StageTelemetry) => Promise<T>): Promise<QueryConnectorOutcome<T>> {
    const result = await staged(stage, operation, jobId, work);
    return result.ok ? { outcome: 'FOUND', payload: result.payload } : { outcome: 'TERMINAL_FAILURE', code: result.code };
  }

  async function command<T>(stage: string, operation: string, jobId: string,
    work: (event: StageTelemetry) => Promise<T>): Promise<CommandConnectorOutcome<T>> {
    const result = await staged(stage, operation, jobId, work);
    return result.ok
      ? { outcome: 'SUCCEEDED', payload: result.payload, receiptReference: `${jobId}/${operation}` }
      : { outcome: 'TERMINAL_FAILURE', code: result.code };
  }

  return {
    queries: {
      imagesFetch: (input, ctx) => query('FetchProductImagesQuery', ctx.operation, input.jobId,
        (event) => productImageQuery(input, event)),
    },
    commands: {
      artworkPrepare: {
        dispatch: (input, ctx) => command('PrepareProductArtworkCommand', ctx.operation, input.product.jobId,
          (event) => prepareArtwork(input, event)),
      },
      voiceoverSynthesize: {
        dispatch: (input, ctx) => command('SynthesizeVoiceoverCommand', ctx.operation, input.prepared.product.jobId,
          (event) => synthesizeVoiceover(input, event, ctx.secrets['elevenlabs-api-key'] ?? '')),
      },
      videoCompose: {
        dispatch: (input, ctx) => command('ComposeVerticalVideoCommand', ctx.operation, input.prepared.product.jobId,
          (event) => composeVideo(input, event)),
      },
    },
  };
}
