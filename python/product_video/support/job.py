from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from ..settings import PROJECT_ROOT

_JOB_ID = re.compile(r'\A[a-f0-9]{32}\Z')


class Job:
    """One generation job and its output directory (output/<32-hex-id>/)."""

    __slots__ = ('id', 'dir')

    def __init__(self, job_id: str) -> None:
        if not isinstance(job_id, str) or not _JOB_ID.match(job_id):
            raise RuntimeError('Invalid job ID')
        self.id = job_id
        self.dir = PROJECT_ROOT / 'output' / job_id

    def initialize(self) -> None:
        try:
            self.dir.mkdir(mode=0o755, parents=True, exist_ok=True)
        except OSError as error:
            raise RuntimeError('Could not create job directory') from error

    def path(self, name: str) -> Path:
        return self.dir / name

    def write(self, name: str, data: str | bytes) -> None:
        payload = data.encode('utf-8') if isinstance(data, str) else data
        target = self.dir / name
        temporary = self.dir / (name + '.tmp')
        try:
            temporary.write_bytes(payload)
            os.replace(temporary, target)
        except OSError as error:
            raise RuntimeError('Could not save ' + name) from error

    def telemetry(self) -> list[dict[str, Any]]:
        path = self.dir / 'telemetry.jsonl'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
