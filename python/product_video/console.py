"""Command-line entry point: demo:run, demo:verify and serve."""
from __future__ import annotations

import json
import os
import secrets
import signal
import sys
from typing import NoReturn

from PIL import Image

from .settings import PROJECT_ROOT, SHARED_ROOT, load_dotenv, setting
from .support import generation, process
from .support.job import Job
from .support.runtime import Runtime

USAGE = 'Usage: python3 bin/console demo:run [product.json] | demo:verify | serve [host:port]'
EXPECTED_STAGES = ['IngestAndValidateProductStep', 'FetchProductImagesQuery', 'PrepareProductArtworkCommand',
                   'ValidateShortScriptStep', 'SynthesizeVoiceoverCommand', 'ComposeVerticalVideoCommand']
PIPELINE_STEPS = ['Ingest And Validate Product', 'Fetch Product Images', 'Prepare Product Artwork',
                  'Generate Short Script', 'Validate Short Script', 'Synthesize Voiceover', 'Compose Vertical Video']


def _exit_on_signal(signum: int, _frame) -> NoReturn:
    raise SystemExit(128 + signum)


def main(argv: list[str]) -> int:
    if sys.version_info < (3, 12):
        print('Python 3.12 or later is required.', file=sys.stderr)
        return 1
    command = argv[1] if len(argv) > 1 else ''
    if command not in ('demo:run', 'demo:verify', 'serve'):
        print(USAGE, file=sys.stderr)
        return 2
    load_dotenv()
    signal.signal(signal.SIGTERM, _exit_on_signal)
    signal.signal(signal.SIGINT, _exit_on_signal)
    runtime = Runtime()
    try:
        if command == 'serve':
            directory = PROJECT_ROOT / 'storage' / 'runtime' / secrets.token_hex(8)
            listen = argv[2] if len(argv) > 2 else '127.0.0.1:' + setting('PORT', '8080')
            return runtime.serve(runtime.start(directory), listen, directory / 'web.log')
        verify = command == 'demo:verify'
        if verify:
            os.environ['LLM_DRIVER'] = 'mock'
            os.environ['TTS_DRIVER'] = 'wav'
        default = SHARED_ROOT / 'fixtures' / 'coffee-grinder.json'
        source = default if verify or len(argv) < 3 else argv[2]
        try:
            with open(source, 'rb') as handle:
                product_json = handle.read(generation.MAX_INPUT + 1).decode('utf-8')
        except OSError as error:
            raise RuntimeError('Could not read the product fixture.') from error
        job = Job(secrets.token_hex(16))
        result = generation.submit(product_json, job, runtime.start(job.dir))
        runtime.stop()
        for event in result['telemetry']:
            print(json.dumps(event, separators=(',', ':')))
        job.write('result.json', json.dumps(result, indent=4))
        print(f"Result: {result['status']}\nOutput: {job.dir}")
        if result.get('error'):
            raise RuntimeError(result['error'])
        if result['status'] == 'storyboard':
            print(result['warning'])
            print(job.path('render.sh').read_text(encoding='utf-8'), end='')
        if verify:
            _verify(job, result)
            print('PASS coffee-grinder-offline')
        return 0
    except (RuntimeError, ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        runtime.stop()


def _check(valid: bool, message: str) -> None:
    if not valid:
        raise RuntimeError(message)


def _verify(job: Job, result: dict) -> None:
    telemetry = result['telemetry']
    _check([e['stage'] for e in telemetry] == EXPECTED_STAGES and {e['status'] for e in telemetry} == {'completed'},
           'Expected six Python stages (around Tier-1 llm.query) to succeed in order.')
    storyboard = json.loads(job.path('storyboard.json').read_text(encoding='utf-8'))
    _check(storyboard['discount'] == 'SAVE 24%' and [b['endMs'] for b in storyboard['beats']] == [3000, 11000, 15000],
           'Incorrect fixture discount or timeline.')
    for i in (1, 2, 3):
        with Image.open(job.path(f'slide-{i}.png')) as slide:
            _check(slide.size == (1080, 1920), 'Unexpected slide dimensions.')
    if result['status'] == 'rendered':
        ffprobe = process.executable(setting('FFPROBE_BIN', 'ffprobe'))
        _check(ffprobe is not None, 'ffprobe is required to verify an MP4.')
        media = json.loads(process.run([ffprobe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json',
                                        'video.mp4'], job.dir, 10))
        streams = {stream['codec_type']: stream for stream in media['streams']}
        _check(streams['video']['codec_name'] == 'h264' and streams['video']['width'] == 1080
               and streams['video']['height'] == 1920 and streams['audio']['codec_name'] == 'aac'
               and abs(float(media['format']['duration']) - 15.0) <= 0.1,
               'Unexpected MP4 codec, dimensions or duration.')
    elif process.executable(setting('FFMPEG_BIN', 'ffmpeg')) is not None:
        raise RuntimeError('FFmpeg is installed but rendering fell back to the storyboard.')
    else:
        _check(all(job.path(name).is_file() for name in ('voiceover.wav', 'captions.srt', 'render.sh')),
               'Incomplete storyboard.')
    replays = sorted((job.dir / 'replay').glob('*.json'))
    if len(replays) == 1:
        replay = json.loads(replays[0].read_text(encoding='utf-8'))
        transitions = replay.get('topology', {}).get('transitions', [])
        _check(replay.get('pipeline') == 'ProductVideo' and replay.get('status') == 'completed'
               and [s.get('step') for s in replay.get('topology', {}).get('steps', [])] == PIPELINE_STEPS
               and [e.get('from') for e in transitions] == PIPELINE_STEPS[:-1]
               and [e.get('to') for e in transitions] == PIPELINE_STEPS[1:],
               'Unexpected native replay status or topology.')
        seen = {(e.get('step'), e.get('event')) for e in replay.get('events', [])}
        for step in PIPELINE_STEPS:
            _check({(step, 'start'), (step, 'emit'), (step, 'success')} <= seen,
                   f'Native replay lacks start, emit, or success for {step}.')
    elif (job.dir / 'replay').is_dir():
        raise RuntimeError('Expected exactly one native TPF replay. See engine.log.')
