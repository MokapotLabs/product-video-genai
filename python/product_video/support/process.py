from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def executable(name: str) -> str | None:
    if '/' in name:
        return name if os.path.isfile(name) and os.access(name, os.X_OK) else None
    return shutil.which(name)


def run(argv: list[str], cwd: str | Path, seconds: float, log: str | Path | None = None) -> str:
    """Run a command with a hard timeout; stderr goes to the log file (or nowhere)."""
    name = os.path.basename(argv[0])
    stderr = open(log, 'ab') if log is not None else subprocess.DEVNULL
    try:
        completed = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=stderr, timeout=seconds, check=False)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f'{name} timed out') from error
    except OSError as error:
        raise RuntimeError(f'Could not launch {name}') from error
    finally:
        if log is not None:
            stderr.close()
    if completed.returncode != 0:
        raise RuntimeError(f'{name} exited with status {completed.returncode}')
    return completed.stdout.decode('utf-8', 'replace').strip()
