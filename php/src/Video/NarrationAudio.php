<?php
declare(strict_types=1);

namespace ProductVideo\Video;

use RuntimeException;

final class NarrationAudio
{
    public const SAMPLE_RATE = 44100;
    public const BYTES_PER_MILLISECOND = 88.2;

    private const WINDOW_BYTES = 882; // 10 ms of 16-bit mono audio.
    private const QUIET_POWER = 22500; // RMS approximately -47 dBFS.

    public static function editBeat(string $pcm, bool $last): string
    {
        $size = strlen($pcm);
        if ($size === 0 || $size % 2 !== 0 || $size > 60 * self::SAMPLE_RATE * 2) {
            throw new RuntimeException('Unexpected narration clip size.');
        }
        $firstSpeech = 0;
        while ($firstSpeech < $size && self::quiet($pcm, $firstSpeech, min(self::WINDOW_BYTES, $size - $firstSpeech))) {
            $firstSpeech += self::WINDOW_BYTES;
        }
        if ($firstSpeech >= $size) {
            throw new RuntimeException('ElevenLabs returned a silent narration clip.');
        }
        $speechEnd = $size;
        while ($speechEnd - $firstSpeech > self::WINDOW_BYTES
            && self::quiet($pcm, $speechEnd - self::WINDOW_BYTES, self::WINDOW_BYTES)) {
            $speechEnd -= self::WINDOW_BYTES;
        }

        // Keep a little room around breaths and word endings.
        $start = max(0, $firstSpeech - 4 * self::WINDOW_BYTES);
        $end = min($size, $speechEnd + 7 * self::WINDOW_BYTES);
        $speech = substr($pcm, $start, $end - $start);
        $withPause = strlen($speech) + ($last ? 26 : 9) * self::WINDOW_BYTES;
        $beatUnit = 10 * self::WINDOW_BYTES; // 100 ms is exactly three frames at 30 fps.
        $paddedSize = intdiv($withPause + $beatUnit - 1, $beatUnit) * $beatUnit;
        return str_pad($speech, $paddedSize, "\0");
    }

    public static function wave(string $pcm): string
    {
        $size = strlen($pcm);
        return pack('a4Va4a4VvvVVvva4V', 'RIFF', $size + 36, 'WAVE', 'fmt ', 16,
            1, 1, self::SAMPLE_RATE, self::SAMPLE_RATE * 2, 2, 16, 'data', $size) . $pcm;
    }

    private static function quiet(string $pcm, int $offset, int $length): bool
    {
        $power = 0;
        foreach (unpack('v*', substr($pcm, $offset, $length)) as $sample) {
            $signed = $sample < 32768 ? $sample : $sample - 65536;
            $power += $signed * $signed;
        }
        return $power < self::QUIET_POWER * intdiv($length, 2);
    }
}
