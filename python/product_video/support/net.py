"""Small, bounded HTTP helpers built on the standard library (no redirects, explicit timeouts)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Mapping

DEFAULT_LIMIT = 4_194_304


class HttpError(RuntimeError):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def request(url: str, body: bytes | None, headers: Mapping[str, str], timeout: float,
            limit: int = DEFAULT_LIMIT) -> bytes:
    method = 'GET' if body is None else 'POST'
    outgoing = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with _OPENER.open(outgoing, timeout=timeout) as reply:
            data = reply.read(limit + 1)
            status = reply.status
    except urllib.error.HTTPError as error:
        raise HttpError(f'HTTP request failed ({error.code}).', error.code) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        reason = getattr(error, 'reason', error)
        raise HttpError(f'Network request failed ({reason}).') from error
    if len(data) > limit:
        raise HttpError('Network request failed (response too large).')
    if status < 200 or status >= 300:
        raise HttpError(f'HTTP request failed ({status}).', status)
    return data


def post_json(url: str, body: Mapping[str, Any], headers: Mapping[str, str] | None = None,
              timeout: float = 30) -> dict[str, Any]:
    raw = request(url, json.dumps(body).encode('utf-8'),
                  {'Content-Type': 'application/json', **(headers or {})}, timeout)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise HttpError('Expected an HTTP JSON object.')
    return data
