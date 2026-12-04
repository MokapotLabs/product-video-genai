<?php
declare(strict_types=1);

define('SKIP_DOTENV', true);
require dirname(__DIR__) . '/src/bootstrap.php';

use ProductVideo\Support\{Generation, Job};

$method = $_SERVER['REQUEST_METHOD'];
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
header('X-Content-Type-Options: nosniff');

if ($path === '/' && $method === 'GET') {
    header('Content-Type: text/html; charset=utf-8');
    readfile(SHARED_ROOT . '/web/demo.html');
    exit;
}
if ($path === '/health' && $method === 'GET') {
    response(['status' => 'ok'], 200);
}
$sample = match ($path) {
    '/sample.json', '/samples/coffee-grinder.json' => 'coffee-grinder.json',
    '/samples/kiteboard.json' => 'kiteboard.json',
    '/samples/padel-racket.json' => 'padel-racket.json',
    default => null,
};
if ($sample !== null && $method === 'GET') {
    header('Content-Type: application/json');
    readfile(SHARED_ROOT . '/fixtures/' . $sample);
    exit;
}
if ($path === '/api/v1/videos/generate') {
    if ($method !== 'POST') {
        header('Allow: POST');
        response(['error' => 'Use POST for generation.'], 405);
    }
    $contentType = explode(';', strtolower($_SERVER['CONTENT_TYPE'] ?? ''), 2)[0];
    if (trim($contentType) !== 'application/json') {
        response(['error' => 'Send application/json.'], 415);
    }
    $body = file_get_contents('php://input', length: Generation::MAX_INPUT + 1);
    if ($body === false || strlen($body) > Generation::MAX_INPUT) {
        response(['error' => 'Product JSON exceeds 16 KiB.'], 413);
    }
    $engine = setting('VIDEO_ENGINE_URL');
    if ($engine === '') {
        response(['error' => 'Start the service with php bin/console serve.'], 503);
    }
    try {
        $result = Generation::submit($body, new Job(bin2hex(random_bytes(16))), $engine);
        response($result, match ($result['status']) {
            'invalid' => 422,
            'failed' => 502,
            default => 200,
        });
    } catch (Throwable) {
        response(['error' => 'Could not process the request.'], 500);
    }
}
if (in_array($method, ['GET', 'HEAD'], true)
    && preg_match('~\A/output/([a-f0-9]{32})/(video\.mp4|slide-[1-3]\.png|captions\.srt|render\.sh|voiceover\.wav|storyboard\.json|telemetry\.jsonl)\z~', (string) $path, $parts)) {
    $job = new Job($parts[1]);
    $file = $job->dir . '/' . $parts[2];
    if (is_file($file)) {
        media($file, $method === 'HEAD');
    }
}
response(['error' => 'Not found.'], 404);

function response(array $body, int $status): never
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    echo json_encode($body, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES);
    exit;
}

function media(string $file, bool $head): never
{
    $stream = fopen($file, 'rb');
    $size = filesize($file);
    if ($stream === false || $size === false || $size === 0) {
        response(['error' => 'Media unavailable.'], 404);
    }
    $mime = match (pathinfo($file, PATHINFO_EXTENSION)) {
        'mp4' => 'video/mp4',
        'wav' => 'audio/wav',
        'png' => 'image/png',
        'json' => 'application/json',
        default => 'text/plain; charset=utf-8',
    };
    header('Accept-Ranges: bytes');
    $start = 0;
    $end = $size - 1;
    $range = $_SERVER['HTTP_RANGE'] ?? '';
    if ($range !== '') {
        if (!preg_match('/\Abytes=([0-9]{0,15})-([0-9]{0,15})\z/', $range, $match)
            || ($match[1] === '' && ($match[2] === '' || (int) $match[2] === 0))) {
            header("Content-Range: bytes */$size");
            response(['error' => 'Invalid byte range.'], 416);
        }
        if ($match[1] === '') {
            $start = max(0, $size - (int) $match[2]);
        } else {
            $start = (int) $match[1];
            if ($match[2] !== '') {
                $end = min($end, (int) $match[2]);
            }
        }
        if ($start > $end) {
            header("Content-Range: bytes */$size");
            response(['error' => 'Byte range is outside the media file.'], 416);
        }
        http_response_code(206);
        header("Content-Range: bytes $start-$end/$size");
    }
    $remaining = $end - $start + 1;
    header('Content-Type: ' . $mime);
    header('Content-Length: ' . $remaining);
    if (!$head) {
        fseek($stream, $start);
        while ($remaining > 0 && !feof($stream)) {
            $chunk = fread($stream, min(65536, $remaining));
            if ($chunk === false || $chunk === '') {
                break;
            }
            echo $chunk;
            $remaining -= strlen($chunk);
        }
    }
    fclose($stream);
    exit;
}
