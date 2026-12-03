<?php
declare(strict_types=1);

namespace ProductVideo\Support;

use RuntimeException;

final class Http
{
    public static function json(string $url, array $body, array $headers = [], int $timeout = 30): array
    {
        $raw = self::request($url, json_encode($body, JSON_THROW_ON_ERROR),
            ['Content-Type: application/json', ...$headers], $timeout);
        $data = json_decode($raw, true, 32, JSON_THROW_ON_ERROR);
        if (!is_array($data)) {
            throw new RuntimeException('Expected an HTTP JSON object.');
        }
        return $data;
    }

    public static function request(
        string $url, ?string $body, array $headers, int $timeout, int $limit = 4194304, array $options = []
    ): string {
        $response = '';
        $curl = curl_init($url);
        curl_setopt_array($curl, $options + [
            CURLOPT_PROTOCOLS => CURLPROTO_HTTPS | CURLPROTO_HTTP,
            CURLOPT_FOLLOWLOCATION => false,
            CURLOPT_CONNECTTIMEOUT => min(3, $timeout),
            CURLOPT_TIMEOUT => $timeout,
            CURLOPT_HTTPHEADER => $headers,
            CURLOPT_WRITEFUNCTION => static function ($handle, string $chunk) use (&$response, $limit): int {
                if (strlen($response) + strlen($chunk) > $limit) {
                    return 0;
                }
                $response .= $chunk;
                return strlen($chunk);
            },
        ]);
        if ($body !== null) {
            curl_setopt($curl, CURLOPT_POSTFIELDS, $body);
        }
        $ok = curl_exec($curl);
        $status = (int) curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
        $transport = $ok === false ? curl_strerror(curl_errno($curl)) : null;
        curl_close($curl);
        if ($ok === false || $status < 200 || $status >= 300) {
            throw new RuntimeException($status >= 400 ? "HTTP request failed ($status)."
                : ($transport === null ? "HTTP request failed ($status)." : "Network request failed ($transport)."), $status);
        }
        return $response;
    }
}
