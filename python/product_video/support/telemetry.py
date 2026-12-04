from __future__ import annotations

import fcntl
import json
import resource
import sys
import time
from pathlib import PurePath
from typing import Callable, TypeVar

from generated import types as t

from .job import Job

T = TypeVar('T')


def _peak_memory_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak) if sys.platform == 'darwin' else int(peak) * 1024


class StageTelemetry:
    """Mutable notes a stage can fill in while it runs; written to telemetry.jsonl afterwards."""

    __slots__ = ('adapter', 'cache', 'output', 'warning')

    def __init__(self) -> None:
        self.adapter = 'local'
        self.cache: str | None = None
        self.output: str | None = None
        self.warning: str | None = None

    @staticmethod
    def run(stage: str, context: t.FunctionContext, job: Job, work: Callable[['StageTelemetry'], T]) -> T:
        event = StageTelemetry()
        began = time.perf_counter_ns()
        status = 'completed'
        error_code: str | None = None
        try:
            return work(event)
        except Exception as error:
            status = 'failed'
            rejected = isinstance(error, t.TpfBusinessRejectionError)
            error_code = 'INVALID_PRODUCT' if rejected else None
            event.warning = str(error) if rejected else 'Stage could not complete.'
            raise
        finally:
            job.initialize()
            record = {
                'stage': stage,
                'stepId': context.step_id,
                'stepIndex': context.step_index,
                'status': status,
                'errorCode': error_code,
                'adapter': event.adapter,
                'cache': event.cache,
                'durationMs': round((time.perf_counter_ns() - began) / 1e6, 2),
                'peakMemoryBytes': _peak_memory_bytes(),
                'outputPath': event.output,
                'outputUrl': None if event.output is None else f'/output/{job.id}/{PurePath(event.output).name}',
                'warning': event.warning,
            }
            with open(job.dir / 'telemetry.jsonl', 'a', encoding='utf-8') as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                handle.write(json.dumps(record, separators=(',', ':')) + '\n')
