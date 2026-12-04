import type { FunctionHandlers } from '../../generated/types.ts';
import { Job } from '../support/job.ts';
import { StageTelemetry } from '../support/telemetry.ts';
import { ingestAndValidateProduct } from './ingest-and-validate-product.ts';
import { validateShortScript } from './validate-short-script.ts';

/** The two pure function steps. TPF calls them over its signed loopback contract. */
export function videoHandlers(enabled: boolean): FunctionHandlers {
  const guard = (what: string): void => {
    if (!enabled) {
      throw new Error(`${what} is only available on the function host.`);
    }
  };
  return {
    ingestAndValidateProduct: (input, ctx) => {
      guard('Product validation');
      return StageTelemetry.run('IngestAndValidateProductStep', ctx, new Job(input.jobId),
        () => ingestAndValidateProduct(input));
    },
    validateShortScript: (input, ctx) => {
      guard('Script validation');
      return StageTelemetry.run('ValidateShortScriptStep', ctx, new Job(input.prepared.product.jobId),
        (event) => validateShortScript(input, event));
    },
  };
}
