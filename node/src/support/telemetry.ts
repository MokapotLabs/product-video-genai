import { appendFileSync } from 'node:fs';
import { basename } from 'node:path';
import { TpfBusinessRejectionError } from '../../generated/types.ts';
import type { FunctionContext } from '../../generated/types.ts';
import type { Job } from './job.ts';

/** Mutable notes a stage can fill in while it runs; written to telemetry.jsonl afterwards. */
export class StageTelemetry {
  adapter = 'local';
  cache: string | null = null;
  output: string | null = null;
  warning: string | null = null;

  static async run<T>(stage: string, context: FunctionContext, job: Job,
    work: (event: StageTelemetry) => T | Promise<T>): Promise<T> {
    const event = new StageTelemetry();
    const began = process.hrtime.bigint();
    let status = 'completed';
    let errorCode: string | null = null;
    try {
      return await work(event);
    } catch (error) {
      status = 'failed';
      const rejected = error instanceof TpfBusinessRejectionError;
      errorCode = rejected ? 'INVALID_PRODUCT' : null;
      event.warning = rejected ? error.message : 'Stage could not complete.';
      throw error;
    } finally {
      job.initialize();
      appendFileSync(job.path('telemetry.jsonl'), JSON.stringify({
        stage,
        stepId: context.stepId,
        stepIndex: context.stepIndex,
        status,
        errorCode,
        adapter: event.adapter,
        cache: event.cache,
        durationMs: Math.round(Number(process.hrtime.bigint() - began) / 1e4) / 100,
        peakMemoryBytes: process.resourceUsage().maxRSS * 1024,
        outputPath: event.output,
        outputUrl: event.output === null ? null : `/output/${job.id}/${basename(event.output)}`,
        warning: event.warning,
      }) + '\n');
    }
  }
}
