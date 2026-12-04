<?php
declare(strict_types=1);

namespace ProductVideo\Pipeline;

use ProductVideo\Support\{Job, StageTelemetry};
use Tpf\ProductVideo\{FunctionContext, FunctionHandlers, ProductDetails, ScriptedProduct, VideoRequest};

final readonly class VideoHandlers implements FunctionHandlers
{
    public function __construct(private bool $enabled)
    {
    }

    public function ingestAndValidateProduct(VideoRequest $input, FunctionContext $ctx): ProductDetails
    {
        if (!$this->enabled) {
            throw new \LogicException('Product validation is only available on the function host.');
        }
        return StageTelemetry::run('IngestAndValidateProductStep', $ctx, new Job($input->jobId),
            static fn() => (new IngestAndValidateProductStep())($input));
    }

    public function validateShortScript(ScriptedProduct $input, FunctionContext $ctx): ScriptedProduct
    {
        if (!$this->enabled) {
            throw new \LogicException('Script validation is only available on the function host.');
        }
        return StageTelemetry::run('ValidateShortScriptStep', $ctx, new Job($input->prepared->product->jobId),
            static fn(StageTelemetry $event) => (new ValidateShortScriptStep())($input, $event));
    }
}
