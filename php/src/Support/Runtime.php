<?php
declare(strict_types=1);

namespace ProductVideo\Support;

use RuntimeException;

final class Runtime
{
    private array $children = [];

    public function start(string $directory): string
    {
        $tpf = Process::executable('tpf') ?? throw new RuntimeException('Install tpf and add it to PATH.');
        if (!is_file(PROJECT_ROOT . '/generated/host.php')) {
            throw new RuntimeException('Run bin/build before starting the demo.');
        }
        foreach (['curl', 'gd'] as $extension) {
            if (!extension_loaded($extension)) {
                throw new RuntimeException("Enable the PHP $extension extension before starting the demo.");
            }
        }
        if (!is_dir($directory) && !mkdir($directory, 0755, true)) {
            throw new RuntimeException('Could not create runtime directory.');
        }
        $ports = [];
        while (count($ports) < 4) {
            $ports[$this->availablePort()] = true;
        }
        [$webPort, $functionPort, $connectorPort, $mockLlmPort] = array_keys($ports);
        $secret = bin2hex(random_bytes(32));

        // 1. Pure function host: zero API keys, zero media settings
        $this->spawn([PHP_BINARY, PROJECT_ROOT . '/bin/function-host'], $directory . '/php-host.log', [
            'VIDEO_FUNCTION_PORT' => (string) $functionPort,
            'VIDEO_FUNCTION_SECRET' => $secret,
        ]);

        // 2. Tier-2 media connector host: images, GD artwork, ElevenLabs/FFmpeg only (no LLM keys)
        $this->spawn([PHP_BINARY, PROJECT_ROOT . '/bin/function-host', 'connector'], $directory . '/connector-host.log',
            $this->mediaEnvironment() + [
                'VIDEO_CONNECTOR_PORT' => (string) $connectorPort,
                'VIDEO_CONNECTOR_SECRET' => $secret,
            ]);

        // 3. Configure Tier-1 llm.query endpoint (ollama, openai, anthropic, or offline mock)
        [$llmConfig, $llmApiKey] = $this->resolveLlmDriver($directory, $mockLlmPort);
        $runtimePipeline = $this->writeRuntimePipeline($directory, $llmConfig);

        $supportsReplay = $this->supportsReplayFlag($tpf);
        $command = [$tpf, 'dev', '-p', $runtimePipeline, '--function-host', "http://127.0.0.1:$functionPort",
            '--connector-host', "http://127.0.0.1:$connectorPort", '--data-dir', "$directory/dev-state",
            '--port', (string) $webPort, '--max-retries', '0'];
        if ($supportsReplay) {
            $command[] = '--replay-dir';
            $command[] = "$directory/replay";
        }

        // Host-owned secrets: llm-api-key stays strictly inside TPF (Tier 1); elevenlabs-api-key is scoped to Tier 2.
        $secrets = [
            'llm-api-key' => $llmApiKey,
            'elevenlabs-api-key' => setting('TTS_DRIVER', 'elevenlabs') === 'elevenlabs' ? setting('ELEVENLABS_API_KEY') : '',
        ];
        foreach (array_filter($secrets) as $key => $value) {
            $command[] = '--connector-secret';
            $command[] = "$key=$value";
        }
        $this->spawn($command, $directory . '/engine.log', ['TPF_DEV_SECRET' => $secret]
            + array_intersect_key(getenv(), array_flip(['PATH', 'HOME', 'LANG', 'TMPDIR'])));

        $url = "http://127.0.0.1:$webPort";
        $deadline = microtime(true) + 35;
        do {
            try {
                $health = json_decode(Http::request($url . '/health', null, [], 1), true, flags: JSON_THROW_ON_ERROR);
            } catch (RuntimeException | \JsonException) {
                $health = null;
            }
            if (($health['status'] ?? null) === 'UP') {
                if ($supportsReplay && ($health['replayEnabled'] ?? null) !== true) {
                    throw new RuntimeException("TPF started without native replay. Check $directory/engine.log.");
                }
                return $url;
            }
            foreach ($this->children as $child) {
                if (!proc_get_status($child)['running']) {
                    throw new RuntimeException("A TPF process exited during startup. Check $directory.");
                }
            }
            usleep(100000);
        } while (microtime(true) < $deadline);
        throw new RuntimeException("TPF startup timed out. Check $directory.");
    }

    public function serve(string $url, string $listen, string $log): int
    {
        $server = $this->spawn([PHP_BINARY, '-d', 'display_errors=0', '-S', $listen, '-t', PROJECT_ROOT . '/public',
            PROJECT_ROOT . '/public/index.php'], $log, ['VIDEO_ENGINE_URL' => $url]
                + array_intersect_key(getenv(), array_flip(['PHP_CLI_SERVER_WORKERS', 'LANG'])));
        fwrite(STDOUT, "Product Video Generator listening on $listen\n");
        do {
            usleep(200000);
            $status = proc_get_status($server);
            if (!$status['running']) {
                return max(0, $status['exitcode']);
            }
            foreach ($this->children as $child) {
                if ($child !== $server && !proc_get_status($child)['running']) {
                    throw new RuntimeException('A TPF process stopped. Check storage/runtime logs.');
                }
            }
        } while (true);
    }

    public function stop(): void
    {
        foreach (array_reverse($this->children) as $child) {
            if (proc_get_status($child)['running']) {
                proc_terminate($child);
            }
            proc_close($child);
        }
        $this->children = [];
    }

    /** @return array{0: array{protocol: string, baseUri: string, model: string}, 1: string} */
    private function resolveLlmDriver(string $directory, int $mockLlmPort): array
    {
        $driver = strtolower(setting('LLM_DRIVER', 'ollama'));
        return match ($driver) {
            'ollama' => [[
                'protocol' => 'ollama',
                'baseUri' => rtrim(setting('OLLAMA_BASE_URL', 'http://127.0.0.1:11434'), '/'),
                'model' => setting('OLLAMA_MODEL', 'gemma4:12b-it-qat'),
            ], ''],
            'openai' => [[
                'protocol' => 'openai',
                'baseUri' => rtrim(setting('OPENAI_BASE_URL', 'https://api.openai.com/v1'), '/'),
                'model' => setting('OPENAI_MODEL', 'gpt-4.1-mini'),
            ], setting('OPENAI_API_KEY')],
            'anthropic' => [[
                'protocol' => 'anthropic',
                'baseUri' => rtrim(setting('ANTHROPIC_BASE_URL', 'https://api.anthropic.com/v1'), '/'),
                'model' => setting('ANTHROPIC_MODEL', 'claude-sonnet-4-5'),
            ], setting('ANTHROPIC_API_KEY')],
            'mock' => (function () use ($directory, $mockLlmPort): array {
                $this->spawn([PHP_BINARY, PROJECT_ROOT . '/bin/mock-llm-server'], $directory . '/mock-llm.log', [
                    'MOCK_LLM_PORT' => (string) $mockLlmPort,
                ]);
                return [[
                    'protocol' => 'openai',
                    'baseUri' => "http://127.0.0.1:$mockLlmPort/v1",
                    'model' => 'product-video-mock',
                ], ''];
            })(),
            default => throw new RuntimeException("Unknown LLM_DRIVER '$driver'. Use ollama, openai, anthropic or mock."),
        };
    }

    /** @param array{protocol: string, baseUri: string, model: string} $llm */
    private function writeRuntimePipeline(string $directory, array $llm): string
    {
        $source = file_get_contents(SHARED_ROOT . '/pipeline.tpl');
        if ($source === false) {
            throw new RuntimeException('Could not read pipeline.tpl.');
        }
        foreach ($llm as $key => $value) {
            $literal = json_encode($value, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES);
            $source = preg_replace_callback('/^([ \t]*' . $key . '[ \t]*=[ \t]*).*,$/m',
                static fn(array $match): string => $match[1] . $literal . ',', $source, 1, $count);
            if ($source === null || $count !== 1) {
                throw new RuntimeException("Could not set $key in runtime pipeline.tpl.");
            }
        }
        $target = $directory . '/pipeline.tpl';
        if (file_put_contents($target, $source) === false) {
            throw new RuntimeException('Could not write runtime pipeline.tpl.');
        }
        return $target;
    }

    private function supportsReplayFlag(string $tpf): bool
    {
        try {
            return str_contains(Process::run([$tpf, 'dev', '--help'], PROJECT_ROOT, 5), '--replay-dir');
        } catch (RuntimeException) {
            return false;
        }
    }

    private function mediaEnvironment(): array
    {
        return array_intersect_key(getenv(), array_flip([
            'PATH', 'LANG', 'TMPDIR', 'CURL_CA_BUNDLE', 'SSL_CERT_FILE', 'SSL_CERT_DIR',
            'TTS_DRIVER', 'ELEVENLABS_VOICE_ID', 'ELEVENLABS_MODEL',
            'OLLAMA_BASE_URL', 'OLLAMA_TTS_BASE_URL', 'OLLAMA_TTS_MODEL', 'OLLAMA_TTS_VOICE',
            'IMAGE_HOST_ALLOWLIST', 'FFMPEG_BIN', 'FFPROBE_BIN', 'FONT_PATH', 'DISPLAY_FONT_PATH',
        ]));
    }

    private function spawn(array $argv, string $log, array $environment)
    {
        $child = proc_open($argv, [0 => ['file', '/dev/null', 'r'], 1 => ['file', $log, 'a'],
            2 => ['file', $log, 'a']], $pipes, PROJECT_ROOT, $environment);
        if (!is_resource($child)) {
            throw new RuntimeException('Could not launch ' . basename($argv[0]));
        }
        $this->children[] = $child;
        return $child;
    }

    private function availablePort(): int
    {
        $socket = @stream_socket_server('tcp://127.0.0.1:0', $errno, $error);
        if ($socket === false) {
            throw new RuntimeException("Could not bind an internal loopback port ($error).");
        }
        $name = stream_socket_get_name($socket, false);
        fclose($socket);
        return (int) substr(strrchr($name, ':'), 1);
    }
}
