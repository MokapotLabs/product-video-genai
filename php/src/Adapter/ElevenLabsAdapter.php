<?php
declare(strict_types=1);

namespace ProductVideo\Adapter;

use ProductVideo\Support\Http;
use RuntimeException;

final readonly class ElevenLabsAdapter implements VoiceoverAdapter
{
    public function __construct(private string $key, private string $voice, private string $model)
    {
    }

    public function synthesize(string $text, string $path, int $milliseconds): ?string
    {
        $dir = PROJECT_ROOT . '/storage/cache/tts';
        if (!is_dir($dir) && !@mkdir($dir, 0755, true) && !is_dir($dir)) {
            throw new RuntimeException('Could not initialize TTS cache.');
        }
        $cache = $dir . '/' . hash('sha256', $this->voice . $this->model . $text) . '.mp3';
        $lock = @fopen($cache . '.lock', 'c');
        if ($lock === false) {
            throw new RuntimeException('Could not open the TTS cache lock. Check that the app can write to storage/cache/tts.');
        }
        try {
            if (!flock($lock, LOCK_EX)) {
                throw new RuntimeException('Could not lock TTS cache.');
            }
            $hit = is_file($cache) && filesize($cache) > 0;
            if (!$hit) {
                try {
                    $audio = Http::request('https://api.elevenlabs.io/v1/text-to-speech/' . rawurlencode($this->voice)
                        . '?output_format=mp3_44100_128', json_encode([
                            'text' => $text, 'model_id' => $this->model,
                        ], JSON_THROW_ON_ERROR), ['Content-Type: application/json', 'Accept: audio/mpeg',
                            'xi-api-key: ' . $this->key], 18);
                } catch (RuntimeException $error) {
                    $reason = match ($error->getCode()) {
                        401, 403 => 'Check the API key and its Text to Speech permission.',
                        404 => 'Check the configured voice ID and model.',
                        429 => 'Check remaining credits and provider rate limits.',
                        default => '',
                    };
                    throw new RuntimeException(trim('ElevenLabs: ' . $error->getMessage() . ' ' . $reason), previous: $error);
                }
                if (!str_starts_with($audio, 'ID3') && !preg_match('/\A\xff[\xe0-\xff]/', $audio)) {
                    throw new RuntimeException('ElevenLabs returned invalid audio.');
                }
                if (file_put_contents($cache . '.tmp', $audio) !== strlen($audio) || !rename($cache . '.tmp', $cache)) {
                    throw new RuntimeException('Could not save cached audio.');
                }
            }
            if (!copy($cache, $path)) {
                throw new RuntimeException('Could not copy cached audio.');
            }
            return $hit ? 'hit' : 'miss';
        } finally {
            fclose($lock);
        }
    }
}
