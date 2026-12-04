<?php
declare(strict_types=1);

namespace ProductVideo\Support;

use RuntimeException;

final class Process
{
    public static function executable(string $name): ?string
    {
        if (str_contains($name, '/')) {
            return is_file($name) && is_executable($name) ? $name : null;
        }
        foreach (explode(PATH_SEPARATOR, (string) getenv('PATH')) as $dir) {
            $path = $dir . '/' . $name;
            if ($dir !== '' && is_file($path) && is_executable($path)) {
                return $path;
            }
        }
        return null;
    }

    public static function run(array $argv, string $cwd, int $seconds, ?string $log = null): string
    {
        $process = proc_open($argv, [0 => ['file', '/dev/null', 'r'], 1 => ['pipe', 'w'],
            2 => ['file', $log ?? '/dev/null', 'a']], $pipes, $cwd);
        if (!is_resource($process)) {
            throw new RuntimeException('Could not launch ' . basename($argv[0]));
        }
        stream_set_blocking($pipes[1], false);
        $end = microtime(true) + $seconds;
        $output = '';
        try {
            do {
                $output .= stream_get_contents($pipes[1]);
                $status = proc_get_status($process);
                if (!$status['running']) {
                    $output .= stream_get_contents($pipes[1]);
                    if ($status['exitcode'] !== 0) {
                        throw new RuntimeException(basename($argv[0]) . ' exited with status ' . $status['exitcode']);
                    }
                    return trim($output);
                }
                usleep(20000);
            } while (microtime(true) < $end);
            proc_terminate($process, 9);
            throw new RuntimeException(basename($argv[0]) . ' timed out');
        } finally {
            fclose($pipes[1]);
            proc_close($process);
        }
    }
}
