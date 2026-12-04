from __future__ import annotations

import os

from generated import types as t

from ..adapter.elevenlabs import ElevenLabsAdapter
from ..adapter.offline_wav import OfflineWavAdapter
from ..settings import setting
from ..support import process
from ..support.job import Job
from ..support.telemetry import StageTelemetry
from ..video import narration_audio

BEAT_MS = (3000, 8000, 4000)


class SynthesizeVoiceoverCommand:
    def __call__(self, scripted: t.ScriptedProduct, event: StageTelemetry, key: str) -> t.VoicedProduct:
        job = Job(scripted.prepared.product.jobId)
        driver = setting('TTS_DRIVER', 'elevenlabs')
        if driver not in ('elevenlabs', 'wav'):
            raise RuntimeError('Unknown TTS_DRIVER.')
        ffmpeg = process.executable(setting('FFMPEG_BIN', 'ffmpeg'))
        durations: list[int] | None = None
        if driver == 'elevenlabs':
            if key == '':
                event.warning = 'Voiceover unavailable. Set an ElevenLabs API key with Text to Speech access.'
            elif ffmpeg is None:
                event.warning = 'Voiceover unavailable. FFmpeg is required to assemble the narration.'
            else:
                try:
                    durations = self._cloud(scripted, job, event, key, ffmpeg)
                except RuntimeError as error:
                    event.warning = f'Voiceover unavailable. {error}'
        if durations is None:
            event.adapter = 'silent-wav'
            if driver == 'elevenlabs':
                event.warning = (event.warning or '') + ' The video uses captions without narration.'
            durations = list(BEAT_MS)
            OfflineWavAdapter().synthesize('', str(job.path('voiceover.wav')), sum(durations))
        beats, start = [], 0
        for index, beat in enumerate(scripted.beats):
            end = start + durations[index]
            beats.append(t.TimedBeat(narration=beat.narration, caption=beat.caption, startMs=start, endMs=end))
            start = end
        return t.VoicedProduct(prepared=scripted.prepared, audio='voiceover.wav', beats=tuple(beats))

    def _cloud(self, scripted: t.ScriptedProduct, job: Job, event: StageTelemetry, key: str, ffmpeg: str) -> list[int]:
        adapter = ElevenLabsAdapter(key, setting('ELEVENLABS_VOICE_ID', '21m00Tcm4TlvDq8ikWAM'),
                                    setting('ELEVENLABS_MODEL', 'eleven_v4'))
        hits: list[str | None] = []
        durations: list[int] = []
        narration = b''
        last_beat = len(scripted.beats) - 1
        for i, beat in enumerate(scripted.beats):
            clip = job.path(f'beat-{i}.mp3')
            hits.append(adapter.synthesize(beat.narration, str(clip), BEAT_MS[i]))
            event.cache = hits[0] if len(set(hits)) == 1 else 'mixed'
            pcm_path = job.path(f'beat-{i}.pcm')
            try:
                process.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', str(clip),
                             '-vn', '-ac', '1', '-ar', str(narration_audio.SAMPLE_RATE), '-f', 's16le', str(pcm_path)],
                            job.dir, 8, job.path('voiceover-ffmpeg.log'))
                with open(pcm_path, 'rb') as handle:
                    pcm = handle.read(60 * narration_audio.SAMPLE_RATE * 2 + 1)
            except RuntimeError as error:
                raise RuntimeError('ElevenLabs returned a clip that FFmpeg could not decode.') from error
            except OSError as error:
                raise RuntimeError('Could not read the decoded narration clip.') from error
            finally:
                try:
                    os.unlink(pcm_path)
                except OSError:
                    pass
            edited = narration_audio.edit_beat(pcm, i == last_beat)
            narration += edited
            durations.append(round(len(edited) / narration_audio.BYTES_PER_MILLISECOND))
        job.write('voiceover.wav', narration_audio.wave(narration))
        event.adapter = 'elevenlabs'
        return durations
