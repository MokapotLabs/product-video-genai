<?php
declare(strict_types=1);

namespace ProductVideo\Connector;

use ProductVideo\Support\{Job, StageTelemetry};
use Throwable;
use Tpf\ProductVideo\{
    CommandConnectorContext, ConnectorHandlers, FetchedProduct, FunctionContext,
    ProductDetails, QueryConnectorContext, ScriptedProduct, VoicedProduct
};

final readonly class VideoConnectors implements ConnectorHandlers
{
    /** @var array<string, FunctionContext> */
    private array $steps;

    public function __construct(private bool $enabled)
    {
        $steps = [];
        if ($enabled) {
            $manifest = json_decode((string) file_get_contents(PROJECT_ROOT . '/generated/META-INF/pipeline/polyglot-manifest.json'),
                true, flags: JSON_THROW_ON_ERROR);
            foreach ($manifest['steps'] as $step) {
                if (isset($step['connectorOperation']) && ($step['connectorProvider'] ?? null) === 'polyglot.connector') {
                    $steps[$step['connectorOperation']] = new FunctionContext($step['stepId'], $step['stepIndex']);
                }
            }
        }
        $this->steps = $steps;
    }

    public function queryImagesFetch(ProductDetails $input, QueryConnectorContext $ctx): array
    {
        return $this->invoke('FetchProductImagesQuery', $ctx->operation, $input->jobId, 'FOUND',
            fn(StageTelemetry $event) => (new ProductImageQuery())($input, $event));
    }

    public function dispatchArtworkPrepare(FetchedProduct $input, CommandConnectorContext $ctx): array
    {
        return $this->invoke('PrepareProductArtworkCommand', $ctx->operation, $input->product->jobId, 'SUCCEEDED',
            fn(StageTelemetry $event) => (new PrepareArtworkCommand())($input, $event));
    }

    public function dispatchVoiceoverSynthesize(ScriptedProduct $input, CommandConnectorContext $ctx): array
    {
        return $this->invoke('SynthesizeVoiceoverCommand', $ctx->operation, $input->prepared->product->jobId, 'SUCCEEDED',
            fn(StageTelemetry $event) => (new SynthesizeVoiceoverCommand())($input, $event, $ctx->secrets['elevenlabs-api-key'] ?? ''));
    }

    public function dispatchVideoCompose(VoicedProduct $input, CommandConnectorContext $ctx): array
    {
        return $this->invoke('ComposeVerticalVideoCommand', $ctx->operation, $input->prepared->product->jobId, 'SUCCEEDED',
            fn(StageTelemetry $event) => (new ComposeVideoCommand())($input, $event));
    }

    private function invoke(string $stage, string $operation, string $jobId, string $outcome, callable $work): array
    {
        if (!$this->enabled) {
            return ['outcome' => 'TERMINAL_FAILURE', 'code' => 'wrong-host'];
        }
        try {
            $payload = StageTelemetry::run($stage, $this->steps[$operation], new Job($jobId), $work);
            return ['outcome' => $outcome, 'payload' => $payload] + ($outcome === 'SUCCEEDED'
                ? ['providerReference' => "$jobId/$operation"] : []);
        } catch (Throwable $failure) {
            error_log(sprintf('Connector %s failed for job %s (%s)', $operation, $jobId, $failure::class));
            return ['outcome' => 'TERMINAL_FAILURE', 'code' => $operation . '-failed'];
        }
    }
}
