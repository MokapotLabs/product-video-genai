"""Browser UI and JSON API for the Python edition, served by the standard library."""
from __future__ import annotations

import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ..settings import SHARED_ROOT
from . import generation
from .job import Job

_SAMPLES = {
    '/sample.json': 'coffee-grinder.json',
    '/samples/coffee-grinder.json': 'coffee-grinder.json',
    '/samples/kiteboard.json': 'kiteboard.json',
    '/samples/padel-racket.json': 'padel-racket.json',
}
_OUTPUT = re.compile(r'\A/output/([a-f0-9]{32})/(video\.mp4|slide-[1-3]\.png|captions\.srt|render\.sh'
                     r'|voiceover\.wav|storyboard\.json|telemetry\.jsonl)\Z')
_RANGE = re.compile(r'\Abytes=([0-9]{0,15})-([0-9]{0,15})\Z')
_MIME = {'.mp4': 'video/mp4', '.wav': 'audio/wav', '.png': 'image/png', '.json': 'application/json'}


def create_server(host: str, port: int, engine_url: str, log: Path) -> ThreadingHTTPServer:
    log_handle = open(log, 'a', encoding='utf-8')

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, format: str, *args: Any) -> None:
            log_handle.write('%s - %s\n' % (self.address_string(), format % args))
            log_handle.flush()

        def do_GET(self) -> None:
            self._route('GET')

        def do_HEAD(self) -> None:
            self._route('HEAD')

        def do_POST(self) -> None:
            self._route('POST')

        def do_PUT(self) -> None:
            self._route('PUT')

        def _route(self, method: str) -> None:
            path = self.path.split('?', 1)[0]
            if path == '/' and method == 'GET':
                return self._file(SHARED_ROOT / 'web' / 'demo.html', 'text/html; charset=utf-8')
            if path == '/health' and method == 'GET':
                return self._json({'status': 'ok'}, 200)
            if path in _SAMPLES and method == 'GET':
                return self._file(SHARED_ROOT / 'fixtures' / _SAMPLES[path], 'application/json')
            if path == '/api/v1/videos/generate':
                return self._generate(method)
            match = _OUTPUT.match(path)
            if method in ('GET', 'HEAD') and match:
                file = Job(match.group(1)).path(match.group(2))
                if file.is_file():
                    return self._media(file, method == 'HEAD')
            self._json({'error': 'Not found.'}, 404)

        def _generate(self, method: str) -> None:
            if method != 'POST':
                return self._json({'error': 'Use POST for generation.'}, 405, {'Allow': 'POST'})
            content_type = (self.headers.get('Content-Type') or '').lower().split(';', 1)[0].strip()
            if content_type != 'application/json':
                return self._json({'error': 'Send application/json.'}, 415)
            length = int(self.headers.get('Content-Length') or 0)
            if length > generation.MAX_INPUT:
                self.close_connection = True  # the oversized body is never read
                return self._json({'error': 'Product JSON exceeds 16 KiB.'}, 413)
            body = self.rfile.read(length).decode('utf-8', 'replace')
            try:
                result = generation.submit(body, Job(secrets.token_hex(16)), engine_url)
            except Exception:
                return self._json({'error': 'Could not process the request.'}, 500)
            self._json(result, {'invalid': 422, 'failed': 502}.get(result['status'], 200))

        def _json(self, body: dict[str, Any], status: int, headers: dict[str, str] | None = None) -> None:
            payload = json.dumps(body, separators=(',', ':')).encode('utf-8')
            self.send_response(status)
            for name, value in {'X-Content-Type-Options': 'nosniff', 'Content-Type': 'application/json; charset=utf-8',
                                'Cache-Control': 'no-store', 'Content-Length': str(len(payload)), **(headers or {})}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(payload)

        def _file(self, file: Path, mime: str) -> None:
            payload = file.read_bytes()
            self.send_response(200)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _media(self, file: Path, head: bool) -> None:
            size = file.stat().st_size
            if size == 0:
                return self._json({'error': 'Media unavailable.'}, 404)
            start, end, status = 0, size - 1, 200
            requested = self.headers.get('Range') or ''
            if requested:
                match = _RANGE.match(requested)
                if not match or (match.group(1) == '' and (match.group(2) == '' or int(match.group(2)) == 0)):
                    return self._json({'error': 'Invalid byte range.'}, 416, {'Content-Range': f'bytes */{size}'})
                if match.group(1) == '':
                    start = max(0, size - int(match.group(2)))
                else:
                    start = int(match.group(1))
                    if match.group(2) != '':
                        end = min(end, int(match.group(2)))
                if start > end:
                    return self._json({'error': 'Byte range is outside the media file.'}, 416,
                                      {'Content-Range': f'bytes */{size}'})
                status = 206
            self.send_response(status)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Accept-Ranges', 'bytes')
            if status == 206:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.send_header('Content-Type', _MIME.get(file.suffix, 'text/plain; charset=utf-8'))
            self.send_header('Content-Length', str(end - start + 1))
            self.end_headers()
            if head:
                return
            with open(file, 'rb') as handle:
                handle.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
