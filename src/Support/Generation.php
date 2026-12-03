<?php
declare(strict_types=1);

namespace ProductVideo\Support;

use RuntimeException;

final class Generation
{
    public const MAX_INPUT = 16384;

    public static function submit(string $json, Job $job, string $engineUrl): array
    {
        if (strlen($json) > self::MAX_INPUT) {
            return ['jobId' => $job->id, 'status' => 'invalid', 'error' => 'Product JSON exceeds 16 KiB.', 'telemetry' => []];
        }
        try {
            $execution = Http::json($engineUrl . '/runs', [
                'tenantId' => 'default',
                'executionKey' => $job->id,
                'payload' => ['jobId' => $job->id, 'productJson' => $json],
            ], timeout: 240);
            $result = $execution['result'] ?? null;
            if (($execution['status'] ?? null) !== 'SUCCEEDED' || !is_array($result)) {
                throw new RuntimeException('TPF did not return a successful VideoResult.');
            }
        } catch (RuntimeException | \JsonException) {
            $telemetry = $job->telemetry();
            $first = $telemetry[0] ?? [];
            $invalid = ($first['errorCode'] ?? null) === 'INVALID_PRODUCT';
            $last = $telemetry === [] ? null : $telemetry[array_key_last($telemetry)];
            $failure = match ($last['status'] ?? null) {
                null => 'Video generation failed before PHP stage telemetry was recorded. See the engine log.',
                'failed' => 'Video generation failed in ' . $last['stage'] . '.',
                default => 'Video generation stopped after ' . $last['stage'] . '. See the engine log.',
            };
            return [
                'jobId' => $job->id, 'status' => $invalid ? 'invalid' : 'failed',
                'error' => $invalid ? $first['warning'] : $failure,
                'telemetry' => $telemetry,
            ];
        }
        $prefix = '/output/' . $job->id . '/';
        $video = $result['video'];
        $telemetry = $job->telemetry();
        $warnings = array_values(array_filter([$result['warning'], ...array_column($telemetry, 'warning')]));
        return [
            'jobId' => $job->id, 'status' => $result['status'],
            'videoUrl' => $video === '' ? null : $prefix . $video,
            'videoPath' => $video === '' ? null : 'output/' . $job->id . '/' . $video,
            'affiliateUrl' => $result['affiliateUrl'],
            'warning' => $warnings === [] ? null : implode(' ', array_unique($warnings)),
            'storyboardUrl' => $prefix . 'storyboard.json',
            'captionsUrl' => $prefix . 'captions.srt',
            'renderCommandUrl' => $prefix . 'render.sh',
            'audioUrl' => $prefix . 'voiceover.wav',
            'telemetryUrl' => $prefix . 'telemetry.jsonl',
            'executionId' => $execution['executionId'] ?? null,
            'slides' => array_map(static fn(int $i): string => $prefix . "slide-$i.png", [1, 2, 3]),
            'telemetry' => $telemetry,
        ];
    }
}
