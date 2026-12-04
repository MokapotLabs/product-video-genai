<?php
declare(strict_types=1);

namespace ProductVideo\Pipeline;

use JsonException;
use Tpf\ProductVideo\{Frame, ProductDetails, TpfBusinessRejectionException, VideoRequest};

final class IngestAndValidateProductStep
{
    public function __invoke(VideoRequest $request): ProductDetails
    {
        try {
            $data = json_decode($request->productJson, true, 12, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            self::reject('Provide a valid product JSON object.');
        }
        if (!is_array($data) || array_is_list($data)) {
            self::reject('Provide a product JSON object.');
        }
        $title = self::label($data['title'] ?? null, 'title', 72);
        $brand = self::label($data['brand'] ?? null, 'brand', 38);
        $currency = strtoupper(self::label($data['currency'] ?? null, 'currency', 3));
        if (!in_array($currency, ['EUR', 'USD', 'GBP', 'CAD', 'AUD', 'CHF'], true)) {
            self::reject('currency must be EUR, USD, GBP, CAD, AUD or CHF.');
        }
        $price = self::cents($data['price'] ?? null);
        $original = self::cents($data['originalPrice'] ?? $data['price'] ?? null);
        $percent = $original > $price ? intdiv(($original - $price) * 100 + intdiv($original, 2), $original) : 0;
        $rating = $data['rating'] ?? null;
        if ((!is_float($rating) && !is_int($rating)) || $rating < 0 || $rating > 5) {
            self::reject('rating must be a number from 0 to 5.');
        }
        $specs = $data['specs'] ?? null;
        if (!is_array($specs) || !array_is_list($specs) || count($specs) !== 4) {
            self::reject('Provide four specs.');
        }
        $specs = array_map(static fn(mixed $spec): string => self::label($spec, 'spec', 40), $specs);
        $frames = $data['frames'] ?? array_fill(0, 3, ['label' => $title]);
        if (!is_array($frames) || !array_is_list($frames) || count($frames) !== 3) {
            self::reject('Provide three frames or omit frames to generate slides.');
        }
        $frames = array_map(static function (mixed $frame): Frame {
            if (!is_array($frame) || array_is_list($frame)) {
                self::reject('Each frame must be an object with a label and optional imageUrl.');
            }
            return new Frame(label: self::label($frame['label'] ?? null, 'frame label', 45),
                imageUrl: isset($frame['imageUrl']) ? self::url($frame['imageUrl']) : '');
        }, $frames);
        $affiliateUrl = self::url($data['affiliateUrl'] ?? null);
        return new ProductDetails(jobId: $request->jobId, title: $title, brand: $brand,
            price: sprintf('%s %d.%02d', $currency, intdiv($price, 100), $price % 100),
            badge: $percent > 0 ? "SAVE $percent%" : '', rating: number_format($rating, 1, '.', ''),
            specs: $specs, frames: $frames, affiliateUrl: $affiliateUrl);
    }

    private static function cents(mixed $amount): int
    {
        if ((!is_numeric($amount) && !is_string($amount))
            || !preg_match('/\A(0|[1-9][0-9]{0,6})(?:\.([0-9]{1,2}))?\z/', (string) $amount, $parts)) {
            self::reject('Prices must be nonnegative amounts with at most two decimal places.');
        }
        return (int) $parts[1] * 100 + (int) str_pad($parts[2] ?? '', 2, '0');
    }

    private static function label(mixed $value, string $field, int $max): string
    {
        if (!is_string($value) || trim($value) === '' || strlen(trim($value)) > $max
            || preg_match('/[\x00-\x1F\x7F]/', $value)) {
            self::reject("$field must be a single line of up to $max bytes.");
        }
        return trim($value);
    }

    private static function url(mixed $value): string
    {
        if (!is_string($value) || strlen($value) > 2048 || !filter_var($value, FILTER_VALIDATE_URL)
            || parse_url($value, PHP_URL_SCHEME) !== 'https' || parse_url($value, PHP_URL_USER) !== null) {
            self::reject('Product and image URLs must use HTTPS and omit credentials.');
        }
        return $value;
    }

    private static function reject(string $message): never
    {
        throw new TpfBusinessRejectionException('INVALID_PRODUCT', $message);
    }
}
