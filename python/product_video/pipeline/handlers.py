from __future__ import annotations

from generated import types as t

from ..support.job import Job
from ..support.telemetry import StageTelemetry
from .ingest_and_validate_product import IngestAndValidateProductStep
from .validate_short_script import ValidateShortScriptStep


class VideoHandlers:
    """The two pure function steps. TPF calls them over its signed loopback contract."""

    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled

    def ingest_and_validate_product(self, input: t.VideoRequest, ctx: t.FunctionContext) -> t.ProductDetails:
        if not self._enabled:
            raise RuntimeError('Product validation is only available on the function host.')
        return StageTelemetry.run('IngestAndValidateProductStep', ctx, Job(input.jobId),
                                  lambda _event: IngestAndValidateProductStep()(input))

    def validate_short_script(self, input: t.ScriptedProduct, ctx: t.FunctionContext) -> t.ScriptedProduct:
        if not self._enabled:
            raise RuntimeError('Script validation is only available on the function host.')
        return StageTelemetry.run('ValidateShortScriptStep', ctx, Job(input.prepared.product.jobId),
                                  lambda event: ValidateShortScriptStep()(input, event))
