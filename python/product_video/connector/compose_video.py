from __future__ import annotations

import json
import os
import shutil

from generated import types as t

from ..settings import setting
from ..support import process
from ..support.job import Job
from ..support.telemetry import StageTelemetry
from ..video import slide_artwork


def _shell_quote(argument: str) -> str:
    """Quote exactly like PHP's escapeshellarg, so every edition writes the same render.sh."""
    return "'" + argument.replace("'", "'\\''") + "'"


def _fit(font: str, text: str, size: int, width: int) -> int:
    # FFmpeg drawtext sizes are pixels; measure at the same pixel size.
    while size > 20 and slide_artwork.text_width(font, size, text) > width:
        size -= 1
    return size


def _timestamp(ms: int) -> str:
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


def _frame_at(ms: int) -> int:
    return -(-ms * 30 // 1000)


class ComposeVideoCommand:
    def __call__(self, voiced: t.VoicedProduct, event: StageTelemetry) -> t.VideoResult:
        product = voiced.prepared.product
        job = Job(product.jobId)
        ffmpeg = process.executable(setting('FFMPEG_BIN', 'ffmpeg'))
        argv = [ffmpeg or 'ffmpeg', '-hide_banner', '-loglevel', 'warning', '-nostdin', '-y', '-filter_complex_threads', '2']
        font = slide_artwork.font('regular')
        bold = slide_artwork.font('bold')
        filters: list[str] = []
        storyboard: list[dict] = []
        srt: list[str] = []
        for i, beat in enumerate(voiced.beats):
            slide = voiced.prepared.slides[i]
            number = i + 1
            shot, graphics = f'shot-{number}.jpg', f'graphics-{number}.png'
            argv += ['-i', shot, '-i', graphics]
            cap = f'caption-{number}.txt'
            job.write(cap, beat.caption)
            size = _fit(font, beat.caption, 32, 800)
            frames = _frame_at(beat.endMs) - _frame_at(beat.startMs)
            last_frame = max(1, frames - 1)
            progress = f'(0.5-0.5*cos(PI*on/{last_frame}))'
            zoom = f'1.084-0.064*{progress}' if i == 2 else f'1.020+0.064*{progress}'
            direction = '-' if i == 1 else '+'
            photo_input = i * 2
            graphic_input = photo_input + 1
            filters.append(f"[{photo_input}:v]scale=1620:2880,zoompan=z='{zoom}':"
                           f"x='iw/2-iw/zoom/2{direction}22*{progress}':y='ih/2-ih/zoom/2':"
                           f"d={frames}:s=1080x1920:fps=30,setsar=1,format=yuv420p[shot{i}]")
            layers = (f'[shot{i}][{graphic_input}:v]overlay=eof_action=repeat:shortest=0'
                      f',drawtext=fontfile=caption-font.ttf:textfile={cap}:expansion=none:'
                      f'fontcolor=0xDED9CB:fontsize={size}:x=96:y=1608')
            if i == 1:
                for j, spec in enumerate(product.specs[:3]):
                    text = f'—  {spec}'
                    file = f'benefit-{j}.txt'
                    job.write(file, text)
                    beat_seconds = (beat.endMs - beat.startMs) / 1000
                    reveal = f'{0.10 if j == 0 else beat_seconds * j / 3:.3f}'
                    y = 1360 + 62 * j
                    spec_size = _fit(bold, text, 39, 840)
                    layers += (f',drawtext=fontfile=bold-font.ttf:textfile={file}:expansion=none:'
                               f'fontcolor=0xF5EFE1:fontsize={spec_size}:y={y}:'
                               f"x='96+20*max(0,1-(t-{reveal})/0.28)':alpha='clip((t-{reveal})/0.28,0,1)'")
            filters.append(f'{layers},format=yuv420p[v{i}]')
            srt.append(f'{i + 1}\n{_timestamp(beat.startMs)} --> {_timestamp(beat.endMs)}\n{beat.caption}')
            storyboard.append({'slide': slide, 'shot': shot, 'graphics': graphics,
                               'startMs': beat.startMs, 'endMs': beat.endMs,
                               'caption': beat.caption, 'narration': beat.narration})
        filters.append('[v0][v1][v2]concat=n=3:v=1:a=0[v]')
        try:
            shutil.copyfile(font, job.path('caption-font.ttf'))
            shutil.copyfile(bold, job.path('bold-font.ttf'))
        except OSError as error:
            raise RuntimeError('Could not stage video fonts.') from error
        argv += ['-i', voiced.audio, '-filter_complex', ';'.join(filters),
                 '-map', '[v]', '-map', f'{len(voiced.beats) * 2}:a:0',
                 '-c:v', 'libx264', '-threads', '2', '-preset', 'fast',
                 '-crf', '17', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart',
                 'video.mp4']
        job.write('render.sh', '#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\n' + ' '.join(map(_shell_quote, argv)) + '\n')
        job.write('captions.srt', '\n\n'.join(srt) + '\n')
        job.write('storyboard.json', json.dumps({
            'title': product.title, 'offer': product.price, 'discount': product.badge,
            'affiliateUrl': product.affiliateUrl, 'audio': voiced.audio, 'beats': storyboard,
        }, indent=4))
        event.adapter = 'storyboard'
        warning = 'FFmpeg is unavailable. The storyboard contains the render command, slides, captions and voiceover.'
        if ffmpeg is not None:
            try:
                render = [*argv[:-1], 'video.partial.mp4']
                process.run(render, job.dir, 100, job.path('ffmpeg.log'))
                try:
                    os.replace(job.path('video.partial.mp4'), job.path('video.mp4'))
                except OSError as error:
                    raise RuntimeError('Could not publish video.') from error
                event.adapter = 'ffmpeg'
                event.output = f'output/{job.id}/video.mp4'
                return t.VideoResult(jobId=job.id, status='rendered', video='video.mp4',
                                     affiliateUrl=product.affiliateUrl, warning='')
            except RuntimeError:
                try:
                    os.unlink(job.path('video.partial.mp4'))
                except OSError:
                    pass
                warning = 'FFmpeg could not finish rendering. See ffmpeg.log and the storyboard bundle.'
        event.warning = warning
        return t.VideoResult(jobId=job.id, status='storyboard', video='', affiliateUrl=product.affiliateUrl,
                             warning=warning)
