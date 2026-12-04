from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..settings import PROJECT_ROOT, SHARED_ROOT, setting
from . import net, process, web

_MEDIA_ENVIRONMENT = (
    'PATH', 'LANG', 'TMPDIR', 'SSL_CERT_FILE', 'SSL_CERT_DIR',
    'TTS_DRIVER', 'ELEVENLABS_VOICE_ID', 'ELEVENLABS_MODEL',
    'OLLAMA_BASE_URL', 'OLLAMA_TTS_BASE_URL', 'OLLAMA_TTS_MODEL', 'OLLAMA_TTS_VOICE',
    'IMAGE_HOST_ALLOWLIST', 'FFMPEG_BIN', 'FFPROBE_BIN', 'FONT_PATH', 'DISPLAY_FONT_PATH',
)


def _pick(*names: str) -> dict[str, str]:
    return {name: os.environ[name] for name in names if name in os.environ}


def tpf_command() -> list[str]:
    """The tpf CLI, or the command in TPF_BIN (for example a locally built CLI)."""
    command = shlex.split(setting('TPF_BIN', 'tpf'))
    resolved = process.executable(command[0]) if command else None
    if resolved is None:
        raise RuntimeError('Install tpf and add it to PATH, or set TPF_BIN.')
    return [resolved, *command[1:]]


class Runtime:
    """Starts the two Python hosts, an optional mock LLM and `tpf dev`, then waits until TPF is healthy."""

    def __init__(self) -> None:
        self._children: list[subprocess.Popen] = []

    def start(self, directory: Path) -> str:
        tpf = tpf_command()
        if not (PROJECT_ROOT / 'generated' / 'host.py').is_file():
            raise RuntimeError('Run bin/build before starting the demo.')
        directory.mkdir(parents=True, exist_ok=True)
        ports: list[int] = []
        while len(ports) < 4:
            port = _available_port()
            if port not in ports:
                ports.append(port)
        web_port, function_port, connector_port, mock_llm_port = ports
        secret = secrets.token_hex(32)
        host_script = str(PROJECT_ROOT / 'bin' / 'function-host')

        # 1. Pure function host: zero API keys, zero media settings.
        self._spawn([sys.executable, host_script], directory / 'python-host.log', {
            **_pick('PATH', 'LANG'),
            'VIDEO_FUNCTION_PORT': str(function_port),
            'VIDEO_FUNCTION_SECRET': secret,
        })

        # 2. Tier-2 media connector host: images, artwork, ElevenLabs and FFmpeg only (no LLM keys).
        self._spawn([sys.executable, host_script, 'connector'], directory / 'connector-host.log', {
            **_pick(*_MEDIA_ENVIRONMENT),
            'VIDEO_CONNECTOR_PORT': str(connector_port),
            'VIDEO_CONNECTOR_SECRET': secret,
        })

        # 3. Point TPF's built-in llm.query at Ollama, OpenAI, Anthropic or the offline mock.
        llm, llm_api_key = self._resolve_llm_driver(directory, mock_llm_port)
        runtime_pipeline = _write_runtime_pipeline(directory, llm)

        supports_replay = _supports_replay_flag(tpf)
        command = [*tpf, 'dev', '-p', str(runtime_pipeline),
                   '--function-host', f'http://127.0.0.1:{function_port}',
                   '--connector-host', f'http://127.0.0.1:{connector_port}',
                   '--data-dir', str(directory / 'dev-state'),
                   '--port', str(web_port), '--max-retries', '0']
        if supports_replay:
            command += ['--replay-dir', str(directory / 'replay')]

        # Host-owned secrets: llm-api-key stays inside TPF (Tier 1); elevenlabs-api-key is scoped to Tier 2.
        connector_secrets = {
            'llm-api-key': llm_api_key,
            'elevenlabs-api-key': setting('ELEVENLABS_API_KEY') if setting('TTS_DRIVER', 'elevenlabs') == 'elevenlabs' else '',
        }
        for name, value in connector_secrets.items():
            if value:
                command += ['--connector-secret', f'{name}={value}']
        self._spawn(command, directory / 'engine.log',
                    {'TPF_DEV_SECRET': secret, **_pick('PATH', 'HOME', 'LANG', 'TMPDIR', 'JAVA_HOME')})

        url = f'http://127.0.0.1:{web_port}'
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            try:
                health = json.loads(net.request(url + '/health', None, {}, 1))
            except (RuntimeError, ValueError):
                health = None
            if isinstance(health, dict) and health.get('status') == 'UP':
                if supports_replay and health.get('replayEnabled') is not True:
                    raise RuntimeError(f'TPF started without native replay. Check {directory}/engine.log.')
                return url
            for child in self._children:
                if child.poll() is not None:
                    raise RuntimeError(f'A TPF process exited during startup. Check {directory}.')
            time.sleep(0.1)
        raise RuntimeError(f'TPF startup timed out. Check {directory}.')

    def serve(self, engine_url: str, listen: str, log: Path) -> int:
        host, _, port = listen.rpartition(':')
        server = web.create_server(host or '127.0.0.1', int(port), engine_url, log)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(f'Product Video Generator listening on {listen}', flush=True)
        try:
            while True:
                time.sleep(0.2)
                for child in self._children:
                    if child.poll() is not None:
                        raise RuntimeError('A TPF process stopped. Check storage/runtime logs.')
        finally:
            server.shutdown()
            server.server_close()

    def stop(self) -> None:
        for child in reversed(self._children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(self._children):
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        self._children = []

    def _resolve_llm_driver(self, directory: Path, mock_llm_port: int) -> tuple[dict[str, str], str]:
        driver = setting('LLM_DRIVER', 'ollama').lower()
        if driver == 'ollama':
            return {'protocol': 'ollama', 'baseUri': setting('OLLAMA_BASE_URL', 'http://127.0.0.1:11434').rstrip('/'),
                    'model': setting('OLLAMA_MODEL', 'gemma4:12b-it-qat')}, ''
        if driver == 'openai':
            return {'protocol': 'openai', 'baseUri': setting('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/'),
                    'model': setting('OPENAI_MODEL', 'gpt-4.1-mini')}, setting('OPENAI_API_KEY')
        if driver == 'anthropic':
            return {'protocol': 'anthropic',
                    'baseUri': setting('ANTHROPIC_BASE_URL', 'https://api.anthropic.com/v1').rstrip('/'),
                    'model': setting('ANTHROPIC_MODEL', 'claude-sonnet-4-5')}, setting('ANTHROPIC_API_KEY')
        if driver == 'mock':
            self._spawn([sys.executable, str(PROJECT_ROOT / 'bin' / 'mock-llm-server')], directory / 'mock-llm.log',
                        {**_pick('PATH', 'LANG'), 'MOCK_LLM_PORT': str(mock_llm_port)})
            return {'protocol': 'openai', 'baseUri': f'http://127.0.0.1:{mock_llm_port}/v1',
                    'model': 'product-video-mock'}, ''
        raise RuntimeError(f"Unknown LLM_DRIVER '{driver}'. Use ollama, openai, anthropic or mock.")

    def _spawn(self, argv: list[str], log: Path, environment: dict[str, str]) -> subprocess.Popen:
        with open(log, 'ab') as handle:
            try:
                child = subprocess.Popen(argv, cwd=PROJECT_ROOT, env=environment, stdin=subprocess.DEVNULL,
                                         stdout=handle, stderr=handle)
            except OSError as error:
                raise RuntimeError(f'Could not launch {os.path.basename(argv[0])}') from error
        self._children.append(child)
        return child


def _write_runtime_pipeline(directory: Path, llm: dict[str, str]) -> Path:
    """Copy the shared pipeline.tpl, pointing the llm.query connector at the configured provider."""
    try:
        source = (SHARED_ROOT / 'pipeline.tpl').read_text(encoding='utf-8')
    except OSError as error:
        raise RuntimeError('Could not read pipeline.tpl.') from error
    for key in ('protocol', 'baseUri', 'model'):
        source, count = re.subn(rf'^([ \t]*{key}[ \t]*=[ \t]*).*,$',
                                lambda m: m.group(1) + json.dumps(llm[key]) + ',', source, count=1, flags=re.M)
        if count != 1:
            raise RuntimeError(f'Could not set {key} in runtime pipeline.tpl.')
    target = directory / 'pipeline.tpl'
    target.write_text(source, encoding='utf-8')
    return target


def _supports_replay_flag(tpf: list[str]) -> bool:
    try:
        return '--replay-dir' in process.run([*tpf, 'dev', '--help'], PROJECT_ROOT, 15)
    except RuntimeError:
        return False


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]
