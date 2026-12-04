<?php
declare(strict_types=1);

namespace ProductVideo\Video;

use ProductVideo\Support\Job;
use GdImage;
use RuntimeException;
use Tpf\ProductVideo\ProductDetails;

final class SlideArtwork
{
    private const WIDTH = 1080;
    private const HEIGHT = 1920;
    private const BACKGROUND = 0x171A16;
    private const INK = 0xF5EFE1;
    private const MUTED = 0xC6C7BA;
    private const ACCENT = 0xE2B977;

    public static function font(string $style): string
    {
        $candidates = match ($style) {
            'display' => [setting('DISPLAY_FONT_PATH'),
                '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf', '/System/Library/Fonts/Supplemental/Georgia.ttf'],
            'bold' => [setting('FONT_PATH'),
                '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf'],
            default => [setting('FONT_PATH'),
                '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/System/Library/Fonts/Supplemental/Arial.ttf'],
        };
        foreach ($candidates as $candidate) {
            if ($candidate !== '' && is_readable($candidate)) {
                return $candidate;
            }
        }
        throw new RuntimeException('Install DejaVu Sans and Serif or configure readable TrueType fonts.');
    }

    public function write(ProductDetails $product, int $index, ?GdImage $photo, bool $studio, Job $job): string
    {
        $shot = imagecreatetruecolor(self::WIDTH, self::HEIGHT);
        $graphics = imagecreatetruecolor(self::WIDTH, self::HEIGHT);
        if ($shot === false || $graphics === false) {
            throw new RuntimeException('Could not allocate video artwork.');
        }
        imagefill($shot, 0, 0, self::BACKGROUND);
        imagealphablending($graphics, false);
        imagesavealpha($graphics, true);
        imagefill($graphics, 0, 0, 0x7F000000);
        imagealphablending($graphics, true);
        if ($photo !== null) {
            $this->photo($shot, $photo, $studio);
        }

        $display = self::font('display');
        $sans = self::font('regular');
        $bold = self::font('bold');
        $this->line($graphics, $bold, strtoupper($product->brand), 96, 148, 26, self::INK);
        imagefilledrectangle($graphics, 96, 183, 162, 186, self::ACCENT);
        $title = $index === 1 && $product->frames[$index]->label !== $product->title
            ? $product->frames[$index]->label : $product->title;
        $this->headline($graphics, $display, $title);

        if ($photo === null) {
            $this->line($shot, $display, $product->specs[$index === 2 ? 3 : $index], 96, 969, 78, self::ACCENT);
        }
        if ($index === 0) {
            $this->line($graphics, $bold, $product->rating . ' / 5', 96, 1460, 44, self::INK, 245);
            $this->line($graphics, $sans, 'Customer rating', 96, 1510, 24, self::MUTED);
        } elseif ($index === 2) {
            [$currency, $amount] = explode(' ', $product->price, 2);
            $price = match ($currency) {
                'EUR' => '€' . $amount,
                'USD' => '$' . $amount,
                'GBP' => '£' . $amount,
                default => $product->price,
            };
            $this->line($graphics, $display, $price, 96, 1468, 92, self::INK, 750);
            $this->line($graphics, $bold, $product->badge, 102, 1532, 24, self::ACCENT);
        }

        $number = $index + 1;
        if (!imagejpeg($shot, $job->dir . "/shot-$number.jpg", 94)
            || !imagepng($graphics, $job->dir . "/graphics-$number.png", 3)) {
            throw new RuntimeException('Could not encode video layers.');
        }
        imagecopy($shot, $graphics, 0, 0, 0, 0, self::WIDTH, self::HEIGHT);
        if ($index === 1) {
            foreach (array_slice($product->specs, 0, 3) as $i => $spec) {
                $this->line($shot, $bold, $spec, 96, 1400 + 62 * $i, 29, self::INK, 840);
            }
        }
        $slide = "slide-$number.png";
        if (!imagepng($shot, $job->dir . '/' . $slide, 3)) {
            throw new RuntimeException('Could not encode storyboard slide.');
        }
        return $slide;
    }

    private function photo(GdImage $shot, GdImage $photo, bool $studio): void
    {
        $height = 1060;
        $top = 364;
        if ($studio) {
            imagecopyresampled($shot, $photo, 0, $top, 0, 0, self::WIDTH, $height, imagesx($photo), imagesy($photo));
        } else {
            $scale = min(960 / imagesx($photo), $height / imagesy($photo));
            $w = max(1, (int) round(imagesx($photo) * $scale));
            $h = max(1, (int) round(imagesy($photo) * $scale));
            imagecopyresampled($shot, $photo, intdiv(self::WIDTH - $w, 2), $top + intdiv($height - $h, 2),
                0, 0, $w, $h, imagesx($photo), imagesy($photo));
        }
        foreach ([$top => [150, 1], $top + $height - 1 => [240, -1]] as $edge => [$length, $direction]) {
            for ($i = 0; $i < $length; $i++) {
                $opacity = (1 - $i / $length) ** 2;
                $shade = ((int) round(127 * (1 - $opacity)) << 24) | self::BACKGROUND;
                $y = $edge + $i * $direction;
                imageline($shot, 0, $y, self::WIDTH - 1, $y, $shade);
            }
        }
    }

    private function headline(GdImage $canvas, string $font, string $title): void
    {
        $words = explode(' ', $title);
        $lead = '';
        while (count($words) > 1 && $this->width($font, 72, trim($lead . ' ' . $words[0])) <= 860) {
            $lead = trim($lead . ' ' . array_shift($words));
        }
        if ($lead === '' || $this->width($font, 72, $title) <= 860) {
            $this->line($canvas, $font, $title, 89, 328, 72, self::INK, 870);
            return;
        }
        $this->line($canvas, $font, $lead, 89, 318, 72, self::INK, 870);
        $this->line($canvas, $font, implode(' ', $words), 89, 422, 72, self::INK, 870);
    }

    private function line(GdImage $canvas, string $font, string $label, int $x, int $y, int $size, int $color, int $max = 860): void
    {
        if ($label === '') {
            return;
        }
        while ($size > 14 && $this->width($font, $size, $label) > $max) {
            $size--;
        }
        imagettftext($canvas, $size, 0, $x, $y, $color, $font, $label);
    }

    private function width(string $font, int $size, string $label): int
    {
        $box = imagettfbbox($size, 0, $font, $label);
        return $box === false ? 0 : $box[2] - $box[0];
    }
}
