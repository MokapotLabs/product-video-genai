<?php
declare(strict_types=1);

namespace ProductVideo\Adapter;

use ProductVideo\Support\Http;
use RuntimeException;

final class OllamaVoiceoverAdapter implements VoiceoverAdapter
{
    public function synthesize(string $text, string $path, int $milliseconds): ?string
    {
        $base = rtrim(setting('OLLAMA_TTS_BASE_URL', setting('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')), '/');
        $audio = Http::request($base . '/v1/audio/speech', json_encode([
            'model' => setting('OLLAMA_TTS_MODEL', 'phonon'),
            'voice' => setting('OLLAMA_TTS_VOICE', 'Freya'),
            'input' => $text,
            'response_format' => 'wav',
        ], JSON_THROW_ON_ERROR), ['Content-Type: application/json', 'Accept: audio/wav'], 15);
        if (!str_starts_with($audio, 'RIFF') || substr($audio, 8, 4) !== 'WAVE' || strlen($audio) <= 44) {
            throw new RuntimeException('Ollama returned invalid WAV audio.');
        }
        if (file_put_contents($path, $audio) !== strlen($audio)) {
            throw new RuntimeException('Could not write Ollama narration.');
        }
        return null;
    }
}
