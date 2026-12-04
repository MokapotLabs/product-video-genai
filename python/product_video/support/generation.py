from __future__ import annotations

from typing import Any

from . import net
from .job import Job

MAX_INPUT = 16384


def submit(product_json: str, job: Job, engine_url: str) -> dict[str, Any]:
    """Admit one VideoRequest to the TPF runtime and shape the result for the CLI and HTTP API."""
    if len(product_json.encode('utf-8')) > MAX_INPUT:
        return {'jobId': job.id, 'status': 'invalid', 'error': 'Product JSON exceeds 16 KiB.', 'telemetry': []}
    try:
        execution = net.post_json(engine_url + '/runs', {
            'tenantId': 'default',
            'executionKey': job.id,
            'payload': {'jobId': job.id, 'productJson': product_json},
        }, timeout=240)
        result = execution.get('result')
        if execution.get('status') != 'SUCCEEDED' or not isinstance(result, dict):
            raise RuntimeError('TPF did not return a successful VideoResult.')
    except (RuntimeError, ValueError, OSError):
        telemetry = job.telemetry()
        first = telemetry[0] if telemetry else {}
        invalid = first.get('errorCode') == 'INVALID_PRODUCT'
        last = telemetry[-1] if telemetry else None
        if last is None:
            failure = 'Video generation failed before Python stage telemetry was recorded. See the engine log.'
        elif last.get('status') == 'failed':
            failure = f"Video generation failed in {last['stage']}."
        else:
            failure = f"Video generation stopped after {last['stage']}. See the engine log."
        return {
            'jobId': job.id, 'status': 'invalid' if invalid else 'failed',
            'error': first.get('warning') if invalid else failure,
            'telemetry': telemetry,
        }
    prefix = f'/output/{job.id}/'
    video = result['video']
    telemetry = job.telemetry()
    warnings = [w for w in [result.get('warning'), *(e.get('warning') for e in telemetry)] if w]
    return {
        'jobId': job.id, 'status': result['status'],
        'videoUrl': None if video == '' else prefix + video,
        'videoPath': None if video == '' else f'output/{job.id}/{video}',
        'affiliateUrl': result['affiliateUrl'],
        'warning': ' '.join(dict.fromkeys(warnings)) if warnings else None,
        'storyboardUrl': prefix + 'storyboard.json',
        'captionsUrl': prefix + 'captions.srt',
        'renderCommandUrl': prefix + 'render.sh',
        'audioUrl': prefix + 'voiceover.wav',
        'telemetryUrl': prefix + 'telemetry.jsonl',
        'executionId': execution.get('executionId'),
        'slides': [f'{prefix}slide-{i}.png' for i in (1, 2, 3)],
        'telemetry': telemetry,
    }
