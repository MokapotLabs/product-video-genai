<?php
declare(strict_types=1);

namespace ProductVideo\Connector;

use ProductVideo\Support\{Http, Job, StageTelemetry};
use RuntimeException;
use Tpf\ProductVideo\{FetchedProduct, ProductDetails};

final class ProductImageQuery
{
    public function __invoke(ProductDetails $product, StageTelemetry $event): FetchedProduct
    {
        $job = new Job($product->jobId);
        $job->initialize();
        $images = [];
        $event->adapter = 'bundled-or-supplied';
        foreach ($product->frames as $index => $frame) {
            $name = '';
            if ($frame->imageUrl !== '') {
                $event->adapter = 'https';
                $bytes = $this->fetch($frame->imageUrl);
                if ($bytes === null) {
                    $event->warning = 'One or more product images could not be fetched. Using fallback artwork.';
                } else {
                    $name = "source-$index.image";
                    $job->write($name, $bytes);
                }
            }
            $images[] = $name;
        }
        return new FetchedProduct(product: $product, images: $images);
    }

    private function fetch(string $url): ?string
    {
        $host = strtolower((string) parse_url($url, PHP_URL_HOST));
        $hosts = array_map('trim', explode(',', strtolower(setting('IMAGE_HOST_ALLOWLIST'))));
        if ($host === '' || !in_array($host, $hosts, true)
            || !preg_match('/\A[a-z0-9][a-z0-9.-]+\z/', $host)
            || !in_array(parse_url($url, PHP_URL_PORT), [443, null], true)) {
            return null;
        }
        $addresses = gethostbynamel($host) ?: [];
        foreach ($addresses as $address) {
            if (filter_var($address, FILTER_VALIDATE_IP, FILTER_FLAG_GLOBAL_RANGE) === false) {
                continue;
            }
            try {
                $bytes = Http::request($url, null, ['Accept: image/jpeg, image/png, image/webp'], 4, 5000000, [
                    CURLOPT_PROTOCOLS => CURLPROTO_HTTPS,
                    CURLOPT_RESOLVE => ["$host:443:$address"],
                    CURLOPT_PROXY => '',
                ]);
                $meta = @getimagesizefromstring($bytes);
                if ($meta === false || $meta[0] * $meta[1] > 12000000
                    || !in_array($meta[2], [IMAGETYPE_JPEG, IMAGETYPE_PNG, IMAGETYPE_WEBP], true)) {
                    return null;
                }
                return $bytes;
            } catch (RuntimeException) {
                return null;
            }
        }
        return null;
    }
}
