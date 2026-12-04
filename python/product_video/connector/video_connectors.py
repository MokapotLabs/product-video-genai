from __future__ import annotations

import json
import sys
from typing import Any, Callable, Mapping

from generated import types as t

from ..settings import PROJECT_ROOT
from ..support.job import Job
from ..support.telemetry import StageTelemetry
from .compose_video import ComposeVideoCommand
from .prepare_artwork import PrepareArtworkCommand
from .product_image_query import ProductImageQuery
from .synthesize_voiceover import SynthesizeVoiceoverCommand


class VideoConnectors:
    """The four Tier-2 media connectors. Each outcome tells TPF whether to continue, retry or stop."""

    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled
        self._steps: dict[str, t.FunctionContext] = {}
        if enabled:
            manifest = json.loads((PROJECT_ROOT / 'generated/META-INF/pipeline/polyglot-manifest.json').read_text())
            for step in manifest['steps']:
                if 'connectorOperation' in step and step.get('connectorProvider') == 'polyglot.connector':
                    self._steps[step['connectorOperation']] = t.FunctionContext(step_id=step['stepId'],
                                                                                step_index=step['stepIndex'])

    def query_images_fetch(self, input: t.ProductDetails, ctx: t.QueryConnectorContext) -> Mapping[str, Any]:
        return self._invoke('FetchProductImagesQuery', ctx.operation, input.jobId, 'FOUND',
                            lambda event: ProductImageQuery()(input, event))

    def dispatch_artwork_prepare(self, input: t.FetchedProduct, ctx: t.CommandConnectorContext) -> Mapping[str, Any]:
        return self._invoke('PrepareProductArtworkCommand', ctx.operation, input.product.jobId, 'SUCCEEDED',
                            lambda event: PrepareArtworkCommand()(input, event))

    def dispatch_voiceover_synthesize(self, input: t.ScriptedProduct, ctx: t.CommandConnectorContext) -> Mapping[str, Any]:
        key = ctx.secrets.get('elevenlabs-api-key', '')
        return self._invoke('SynthesizeVoiceoverCommand', ctx.operation, input.prepared.product.jobId, 'SUCCEEDED',
                            lambda event: SynthesizeVoiceoverCommand()(input, event, key))

    def dispatch_video_compose(self, input: t.VoicedProduct, ctx: t.CommandConnectorContext) -> Mapping[str, Any]:
        return self._invoke('ComposeVerticalVideoCommand', ctx.operation, input.prepared.product.jobId, 'SUCCEEDED',
                            lambda event: ComposeVideoCommand()(input, event))

    def _invoke(self, stage: str, operation: str, job_id: str, outcome: str,
                work: Callable[[StageTelemetry], Any]) -> Mapping[str, Any]:
        if not self._enabled:
            return {'outcome': 'TERMINAL_FAILURE', 'code': 'wrong-host'}
        try:
            payload = StageTelemetry.run(stage, self._steps[operation], Job(job_id), work)
        except Exception as failure:
            print(f'Connector {operation} failed for job {job_id} ({type(failure).__name__}: {failure})', file=sys.stderr)
            return {'outcome': 'TERMINAL_FAILURE', 'code': f'{operation}-failed'}
        result: dict[str, Any] = {'outcome': outcome, 'payload': payload}
        if outcome == 'SUCCEEDED':
            result['receiptReference'] = f'{job_id}/{operation}'
        return result
