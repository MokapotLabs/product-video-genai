<?php
declare(strict_types=1);

namespace ProductVideo\Connector;

use ProductVideo\Adapter\{ElevenLabsAdapter, OfflineWavAdapter, OllamaVoiceoverAdapter};
use ProductVideo\Support\{Job, Process, StageTelemetry};
use ProductVideo\Video\NarrationAudio;
use RuntimeException;
use Tpf\ProductVideo\{ScriptedProduct, TimedBeat, VoicedProduct};

final class SynthesizeVoiceoverCommand
{
    private const BEAT_MS = [3000, 8000, 4000];

    public function __invoke(ScriptedProduct $input, StageTelemetry $event, string $key): VoicedProduct
    {
        $job = new Job($input->prepared->product->jobId);
        $driver = setting('TTS_DRIVER', 'elevenlabs');
        if (!in_array($driver, ['elevenlabs', 'ollama', 'wav'], true)) {
            throw new RuntimeException('Unknown TTS_DRIVER.');
        }
        $ffmpeg = Process::executable(setting('FFMPEG_BIN', 'ffmpeg'));
        $durations = null;
        if ($driver !== 'wav') {
            if ($driver === 'elevenlabs' && $key === '') {
                $event->warning = 'Voiceover unavailable. Set an ElevenLabs API key with Text to Speech access.';
            } elseif ($ffmpeg === null) {
                $event->warning = 'Voiceover unavailable. FFmpeg is required to assemble the narration.';
            } else {
                try {
                    $durations = $this->narrate($input, $job, $event, $driver, $key, $ffmpeg);
                } catch (RuntimeException $error) {
                    $event->warning = 'Voiceover unavailable. ' . $error->getMessage();
                }
            }
        }
        if ($durations === null) {
            $event->adapter = 'silent-wav';
            if ($event->warning !== null) {
                $event->warning .= ' The video uses captions without narration.';
            }
            $durations = self::BEAT_MS;
            (new OfflineWavAdapter())->synthesize('', $job->dir . '/voiceover.wav', array_sum($durations));
        }
        $beats = [];
        $start = 0;
        foreach ($input->beats as $index => $beat) {
            $end = $start + $durations[$index];
            $beats[] = new TimedBeat(narration: $beat->narration, caption: $beat->caption, startMs: $start, endMs: $end);
            $start = $end;
        }
        return new VoicedProduct(prepared: $input->prepared, audio: 'voiceover.wav', beats: $beats);
    }

    /** @return list<int> */
    private function narrate(
        ScriptedProduct $input, Job $job, StageTelemetry $event, string $driver, string $key, string $ffmpeg
    ): array
    {
        $adapter = $driver === 'ollama' ? new OllamaVoiceoverAdapter()
            : new ElevenLabsAdapter($key, setting('ELEVENLABS_VOICE_ID', '21m00Tcm4TlvDq8ikWAM'),
                setting('ELEVENLABS_MODEL', 'eleven_v4'));
        $extension = $driver === 'ollama' ? 'wav' : 'mp3';
        $hits = $durations = [];
        $narration = '';
        $lastBeat = array_key_last($input->beats);
        foreach ($input->beats as $i => $beat) {
            $clip = $job->dir . "/beat-$i.$extension";
            $cache = $adapter->synthesize($beat->narration, $clip, self::BEAT_MS[$i]);
            if ($cache !== null) {
                $hits[] = $cache;
                $event->cache = count(array_unique($hits)) === 1 ? $hits[0] : 'mixed';
            }
            $pcmPath = $job->dir . "/beat-$i.pcm";
            try {
                Process::run([$ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', $clip,
                    '-vn', '-ac', '1', '-ar', (string) NarrationAudio::SAMPLE_RATE, '-f', 's16le', $pcmPath],
                    $job->dir, 8, $job->dir . '/voiceover-ffmpeg.log');
                $pcm = @file_get_contents($pcmPath, length: 60 * NarrationAudio::SAMPLE_RATE * 2 + 1);
            } catch (RuntimeException $error) {
                throw new RuntimeException('FFmpeg could not decode the narration clip.', previous: $error);
            } finally {
                @unlink($pcmPath);
            }
            if ($pcm === false) {
                throw new RuntimeException('Could not read the decoded narration clip.');
            }
            $edited = NarrationAudio::editBeat($pcm, $i === $lastBeat);
            $narration .= $edited;
            $durations[] = (int) round(strlen($edited) / NarrationAudio::BYTES_PER_MILLISECOND);
        }
        $job->write('voiceover.wav', NarrationAudio::wave($narration));
        $event->adapter = $driver;
        return $durations;
    }
}
