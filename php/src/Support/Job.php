<?php
declare(strict_types=1);

namespace ProductVideo\Support;

use RuntimeException;

final readonly class Job
{
    public string $dir;

    public function __construct(public string $id)
    {
        if (!preg_match('/\A[a-f0-9]{32}\z/', $id)) {
            throw new RuntimeException('Invalid job ID');
        }
        $this->dir = PROJECT_ROOT . '/output/' . $id;
    }

    public function initialize(): void
    {
        if (!is_dir($this->dir) && !mkdir($this->dir, 0755, true)) {
            throw new RuntimeException('Could not create job directory');
        }
    }

    public function write(string $name, string $data): void
    {
        $path = $this->dir . '/' . $name;
        if (file_put_contents($path . '.tmp', $data) !== strlen($data) || !rename($path . '.tmp', $path)) {
            throw new RuntimeException('Could not save ' . $name);
        }
    }

    public function telemetry(): array
    {
        $path = $this->dir . '/telemetry.jsonl';
        return is_file($path) ? array_map(
            static fn(string $line): array => json_decode($line, true, flags: JSON_THROW_ON_ERROR),
            file($path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES)
        ) : [];
    }
}
