<?php
declare(strict_types=1);

namespace ProductVideo\Adapter;

use RuntimeException;
use Tpf\ProductVideo\ScriptBeat;

final class ScriptFormat
{
    /**
     * Validates canonical ScriptBeat values produced by TPF's Tier-1 llm.query connector.
     *
     * @param list<ScriptBeat> $beats
     * @return list<ScriptBeat>
     */
    public static function validateBeats(array $beats): array
    {
        if (!array_is_list($beats) || count($beats) !== 3) {
            throw new RuntimeException('Invalid script beats.');
        }
        $normalized = [];
        foreach ($beats as $i => $beat) {
            if (!$beat instanceof ScriptBeat) {
                throw new RuntimeException('Invalid script beats.');
            }
            self::assertBeat($beat->narration, $beat->caption, $i);
            $normalized[] = new ScriptBeat(narration: trim($beat->narration), caption: trim($beat->caption));
        }
        return $normalized;
    }

    /** @return list<ScriptBeat> */
    public static function decode(mixed $raw): array
    {
        $script = is_string($raw) ? json_decode($raw, true, 8, JSON_THROW_ON_ERROR) : null;
        $beats = $script['beats'] ?? null;
        if (!is_array($script) || array_keys($script) !== ['beats']
            || !is_array($beats) || !array_is_list($beats) || count($beats) !== 3) {
            throw new RuntimeException('Invalid script beats.');
        }
        $parsed = [];
        foreach ($beats as $i => $beat) {
            if (!is_array($beat) || count($beat) !== 2) {
                throw new RuntimeException('Invalid script beat text.');
            }
            self::assertBeat($beat['narration'] ?? null, $beat['caption'] ?? null, $i);
            $parsed[] = new ScriptBeat(narration: trim($beat['narration']), caption: trim($beat['caption']));
        }
        return $parsed;
    }

    private static function assertBeat(mixed $narration, mixed $caption, int $index): void
    {
        if (!self::line($narration, [100, 175, 115][$index])
            || !preg_match('/(?<!\.)[.!?]\z/u', trim($narration))
            || !self::line($caption, 64)
            || count(preg_split('/\s+/u', trim($narration))) > [8, 21, 10][$index]) {
            throw new RuntimeException('Invalid script beat text.');
        }
    }

    private static function line(mixed $value, int $max): bool
    {
        return is_string($value) && trim($value) !== '' && strlen($value) <= $max
            && !preg_match('/[\x00-\x1F\x7F]/', $value);
    }
}
