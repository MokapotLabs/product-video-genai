import type { ScriptedProduct } from '../../generated/types.ts';
import { mockScript } from '../adapter/mock-script.ts';
import { validateBeats } from '../adapter/script-format.ts';
import type { StageTelemetry } from '../support/telemetry.ts';

/**
 * Pure domain checks for the script that TPF's built-in llm.query step returned.
 * Enforces beat count, spoken word limits, punctuation and caption lengths, and falls back to a
 * deterministic script when a model drifts. No network calls, no disk I/O and no credentials.
 */
export function validateShortScript(scripted: ScriptedProduct, event: StageTelemetry | null = null): ScriptedProduct {
  let beats;
  try {
    beats = validateBeats(scripted.beats);
    if (event !== null) {
      event.adapter = 'tpf-llm-query';
    }
  } catch (error) {
    if (event !== null) {
      event.adapter = 'mock-fallback';
      event.warning = 'Model script did not meet formatting rules; fell back to the sample script. '
        + (error instanceof Error ? error.message : String(error));
    }
    beats = mockScript(scripted.prepared.product);
  }
  return { prepared: scripted.prepared, beats };
}
