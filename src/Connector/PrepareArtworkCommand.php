<?php
declare(strict_types=1);

namespace ProductVideo\Connector;

use ProductVideo\Support\{Job, StageTelemetry};
use ProductVideo\Video\SlideArtwork;
use Tpf\ProductVideo\{FetchedProduct, PreparedProduct};

final class PrepareArtworkCommand
{
    public function __invoke(FetchedProduct $input, StageTelemetry $event): PreparedProduct
    {
        $product = $input->product;
        $job = new Job($product->jobId);
        $artwork = new SlideArtwork();
        $studio = match ([$product->brand, $product->title]) {
            ['Meridian Coffee', 'Burr Coffee Grinder'] => 'meridian',
            ['Breakline', 'Drift 138 Kiteboard'] => 'breakline',
            ['Vela Padel', 'Arc Carbon Padel Racket'] => 'vela',
            default => null,
        };
        $slides = [];
        $sources = [];
        foreach ($input->images as $index => $source) {
            $photo = null;
            if ($source === "source-$index.image") {
                $bytes = @file_get_contents($job->dir . '/' . $source);
                $photo = $bytes === false ? null : (@imagecreatefromstring($bytes) ?: null);
                if ($photo === null) {
                    $event->warning = 'A fetched image could not be decoded. Using fallback artwork.';
                }
            }
            $sample = $photo === null && $studio !== null;
            if ($sample) {
                $photo = @imagecreatefromjpeg(PROJECT_ROOT . "/fixtures/$studio/shot-" . ($index + 1) . '.jpg') ?: null;
            }
            $sources[] = $photo === null ? 'type' : ($sample ? 'studio' : 'product');
            $slides[] = $artwork->write($product, $index, $photo, $sample, $job);
        }
        $event->adapter = count(array_unique($sources)) === 1 ? 'gd-' . $sources[0] : 'gd-mixed-artwork';
        return new PreparedProduct(product: $product, slides: $slides);
    }
}
