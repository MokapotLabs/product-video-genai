<?php
declare(strict_types=1);

namespace ProductVideo\Support;

use Throwable;
use Tpf\ProductVideo\{FunctionContext, TpfBusinessRejectionException};

final class StageTelemetry
{
    public string $adapter = 'local';
    public ?string $cache = null;
    public ?string $output = null;
    public ?string $warning = null;

    public static function run(string $stage, FunctionContext $context, Job $job, callable $work): mixed
    {
        $event = new self();
        $began = hrtime(true);
        memory_reset_peak_usage();
        $status = 'completed';
        $errorCode = null;
        try {
            return $work($event);
        } catch (Throwable $error) {
            $status = 'failed';
            $errorCode = $error instanceof TpfBusinessRejectionException ? 'INVALID_PRODUCT' : null;
            $event->warning = $error instanceof TpfBusinessRejectionException
                ? $error->getMessage() : 'Stage could not complete.';
            throw $error;
        } finally {
            $job->initialize();
            file_put_contents($job->dir . '/telemetry.jsonl', json_encode([
                'stage' => $stage,
                'stepId' => $context->stepId,
                'stepIndex' => $context->stepIndex,
                'status' => $status,
                'errorCode' => $errorCode,
                'adapter' => $event->adapter,
                'cache' => $event->cache,
                'durationMs' => round((hrtime(true) - $began) / 1e6, 2),
                'peakMemoryBytes' => memory_get_peak_usage(),
                'outputPath' => $event->output,
                'outputUrl' => $event->output === null ? null : '/output/' . $job->id . '/' . basename($event->output),
                'warning' => $event->warning,
            ], JSON_THROW_ON_ERROR) . PHP_EOL, FILE_APPEND | LOCK_EX);
        }
    }
}
