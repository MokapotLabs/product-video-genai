<?php
declare(strict_types=1);

namespace ProductVideo\Adapter;

interface VoiceoverAdapter
{
    /** Save one narration clip to a staging path. Return hit, miss, or null. */
    public function synthesize(string $text, string $path, int $milliseconds): ?string;
}
