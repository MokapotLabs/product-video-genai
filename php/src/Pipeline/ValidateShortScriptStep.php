<?php
declare(strict_types=1);

namespace ProductVideo\Pipeline;

use ProductVideo\Adapter\{MockScriptAdapter, ScriptFormat};
use ProductVideo\Support\StageTelemetry;
use RuntimeException;
use Tpf\ProductVideo\ScriptedProduct;

/**
 * Pure domain validation for model-authored script beats produced by TPF's Tier-1 llm.query step.
 * Enforces beat count, spoken word limits, punctuation and caption lengths with deterministic
 * fallback when a model drifts — zero network calls, zero disk I/O and zero credentials.
 */
final class ValidateShortScriptStep
{
    public function __invoke(ScriptedProduct $input, ?StageTelemetry $event = null): ScriptedProduct
    {
        try {
            $beats = ScriptFormat::validateBeats($input->beats);
            if ($event !== null) {
                $event->adapter = 'tpf-llm-query';
            }
        } catch (RuntimeException $error) {
            if ($event !== null) {
                $event->adapter = 'mock-fallback';
                $event->warning = 'Model script did not meet formatting rules; fell back to the sample script. '
                    . $error->getMessage();
            }
            $beats = (new MockScriptAdapter())->generate($input->prepared->product);
        }
        return new ScriptedProduct(prepared: $input->prepared, beats: $beats);
    }
}
