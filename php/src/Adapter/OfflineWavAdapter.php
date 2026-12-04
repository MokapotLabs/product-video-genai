<?php
declare(strict_types=1);

namespace ProductVideo\Adapter;

use ProductVideo\Video\NarrationAudio;
use RuntimeException;

final class OfflineWavAdapter implements VoiceoverAdapter
{
    public function synthesize(string $text, string $path, int $milliseconds): ?string
    {
        $size = intdiv(NarrationAudio::SAMPLE_RATE * $milliseconds, 1000) * 2;
        $wave = NarrationAudio::wave(str_repeat("\0", $size));
        if (file_put_contents($path, $wave) !== strlen($wave)) {
            throw new RuntimeException('Could not write fallback WAV.');
        }
        return null;
    }
}
