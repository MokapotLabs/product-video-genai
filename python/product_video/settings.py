"""Paths and environment settings shared by every module in the Python edition."""
from __future__ import annotations

import os
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Shared by every edition: pipeline.yaml, fixtures/, web/ and .env live one level up.
SHARED_ROOT = PROJECT_ROOT.parent

_ENV_LINE = re.compile(r'\A([A-Z][A-Z0-9_]*)=(.*)\Z')


def load_dotenv() -> None:
    """Read the shared .env file without overriding variables that are already set."""
    path = SHARED_ROOT / '.env'
    if not path.is_file():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        pair = _ENV_LINE.match(line.strip())
        if pair and pair.group(1) not in os.environ:
            os.environ[pair.group(1)] = pair.group(2).strip()


def setting(key: str, default: str = '') -> str:
    return os.environ.get(key, default)
