<?php
declare(strict_types=1);

namespace ProductVideo\Connector;

use ProductVideo\Support\{Job, Process, StageTelemetry};
use ProductVideo\Video\SlideArtwork;
use RuntimeException;
use Tpf\ProductVideo\{VideoResult, VoicedProduct};

final class ComposeVideoCommand
{
    public function __invoke(VoicedProduct $input, StageTelemetry $event): VideoResult
    {
        $product = $input->prepared->product;
        $job = new Job($product->jobId);
        $ffmpeg = Process::executable(setting('FFMPEG_BIN', 'ffmpeg'));
        $argv = [$ffmpeg ?? 'ffmpeg', '-hide_banner', '-loglevel', 'warning', '-nostdin',
            '-y', '-filter_complex_threads', '2'];
        $font = SlideArtwork::font('regular');
        $bold = SlideArtwork::font('bold');
        $filters = [];
        $storyboard = $srt = [];
        foreach ($input->beats as $i => $beat) {
            $slide = $input->prepared->slides[$i];
            $number = $i + 1;
            $shot = "shot-$number.jpg";
            $graphics = "graphics-$number.png";
            $argv = [...$argv, '-i', $shot, '-i', $graphics];
            $cap = "caption-$number.txt";
            $job->write($cap, $beat->caption);
            $size = self::fit($font, $beat->caption, 32, 800);
            $frames = (int) ceil($beat->endMs * 30 / 1000) - (int) ceil($beat->startMs * 30 / 1000);
            $lastFrame = max(1, $frames - 1);
            $progress = "(0.5-0.5*cos(PI*on/$lastFrame))";
            $zoom = $i === 2 ? "1.084-0.064*$progress" : "1.020+0.064*$progress";
            $direction = $i === 1 ? '-' : '+';
            $photoInput = $i * 2;
            $graphicInput = $photoInput + 1;
            $filters[] = "[$photoInput:v]scale=1620:2880,zoompan=z='$zoom':"
                . "x='iw/2-iw/zoom/2{$direction}22*$progress':y='ih/2-ih/zoom/2':"
                . "d=$frames:s=1080x1920:fps=30,setsar=1,format=yuv420p[shot$i]";
            $layers = "[shot$i][$graphicInput:v]overlay=eof_action=repeat:shortest=0"
                . ",drawtext=fontfile=caption-font.ttf:textfile=$cap:expansion=none:"
                . "fontcolor=0xDED9CB:fontsize=$size:x=96:y=1608";
            if ($i === 1) {
                foreach (array_slice($product->specs, 0, 3) as $j => $spec) {
                    $text = "—  $spec";
                    $file = "benefit-$j.txt";
                    $job->write($file, $text);
                    $beatSeconds = ($beat->endMs - $beat->startMs) / 1000;
                    $reveal = sprintf('%.3F', $j === 0 ? 0.10 : $beatSeconds * $j / 3);
                    $y = 1360 + 62 * $j;
                    $specSize = self::fit($bold, $text, 39, 840);
                    $layers .= ",drawtext=fontfile=bold-font.ttf:textfile=$file:expansion=none:"
                        . "fontcolor=0xF5EFE1:fontsize=$specSize:y=$y:"
                        . "x='96+20*max(0,1-(t-$reveal)/0.28)':alpha='clip((t-$reveal)/0.28,0,1)'";
                }
            }
            $filters[] = "$layers,format=yuv420p[v$i]";
            $srt[] = ($i + 1) . "\n" . self::timestamp($beat->startMs) . ' --> ' . self::timestamp($beat->endMs)
                . "\n" . $beat->caption;
            $storyboard[] = ['slide' => $slide, 'shot' => $shot, 'graphics' => $graphics,
                'startMs' => $beat->startMs, 'endMs' => $beat->endMs,
                'caption' => $beat->caption, 'narration' => $beat->narration];
        }
        $filters[] = '[v0][v1][v2]concat=n=3:v=1:a=0[v]';
        if (!copy($font, $job->dir . '/caption-font.ttf') || !copy($bold, $job->dir . '/bold-font.ttf')) {
            throw new RuntimeException('Could not stage video fonts.');
        }
        $argv = [...$argv, '-i', $input->audio, '-filter_complex', implode(';', $filters),
            '-map', '[v]', '-map', (count($input->beats) * 2) . ':a:0',
            '-c:v', 'libx264', '-threads', '2', '-preset', 'fast',
            '-crf', '17', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart',
            'video.mp4'];
        $job->write('render.sh', "#!/bin/sh\nset -eu\ncd \"\$(dirname \"\$0\")\"\n"
            . implode(' ', array_map('escapeshellarg', $argv)) . "\n");
        $job->write('captions.srt', implode("\n\n", $srt) . "\n");
        $job->write('storyboard.json', json_encode(['title' => $product->title, 'offer' => $product->price,
            'discount' => $product->badge, 'affiliateUrl' => $product->affiliateUrl, 'audio' => $input->audio,
            'beats' => $storyboard], JSON_THROW_ON_ERROR | JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES));
        $event->adapter = 'storyboard';
        $warning = 'FFmpeg is unavailable. The storyboard contains the render command, slides, captions and voiceover.';
        if ($ffmpeg !== null) {
            try {
                $render = $argv;
                $render[array_key_last($render)] = 'video.partial.mp4';
                Process::run($render, $job->dir, 100, $job->dir . '/ffmpeg.log');
                if (!rename($job->dir . '/video.partial.mp4', $job->dir . '/video.mp4')) {
                    throw new RuntimeException('Could not publish video.');
                }
                $event->adapter = 'ffmpeg';
                $event->output = 'output/' . $job->id . '/video.mp4';
                return new VideoResult(jobId: $job->id, status: 'rendered', video: 'video.mp4', affiliateUrl: $product->affiliateUrl, warning: '');
            } catch (RuntimeException) {
                @unlink($job->dir . '/video.partial.mp4');
                $warning = 'FFmpeg could not finish rendering. See ffmpeg.log and the storyboard bundle.';
            }
        }
        $event->warning = $warning;
        return new VideoResult(jobId: $job->id, status: 'storyboard', video: '', affiliateUrl: $product->affiliateUrl, warning: $warning);
    }

    private static function fit(string $font, string $text, int $size, int $width): int
    {
        while ($size > 20) {
            $bounds = imagettfbbox($size * 0.75, 0, $font, $text);
            if ($bounds === false || $bounds[2] - $bounds[0] <= $width) {
                break;
            }
            $size--;
        }
        return $size;
    }

    private static function timestamp(int $ms): string
    {
        return sprintf('%02d:%02d:%02d,%03d', intdiv($ms, 3600000), intdiv($ms, 60000) % 60,
            intdiv($ms, 1000) % 60, $ms % 1000);
    }
}
