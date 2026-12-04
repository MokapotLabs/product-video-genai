"""Exercise tpf dev across pure functions, Tier-1 llm.query (with carryFields), and Tier-2 media connectors.

This check is language-neutral: a Python test double plays the foreign hosts, so it proves the shared
pipeline.tpl and TPF's boundary rules that every edition (PHP, Node and Python) relies on.
"""

import hashlib
import hmac
import json
import os
import pathlib
import re
import subprocess
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.request import Request, urlopen

root = pathlib.Path(__file__).resolve().parents[1]
tpf_cmd = os.getenv('TPF_BIN', 'tpf').split()
test_without_credentials = os.getenv('VERIFY_WITHOUT_PROVIDER_KEYS') == '1'
fixture = (root / 'fixtures/coffee-grinder.json').read_text()
_manifest_dir = tempfile.TemporaryDirectory(prefix='product-video-manifest-')
subprocess.run([*tpf_cmd, 'generate', '--lang', 'py', '-p', str(root / 'pipeline.tpl'), '-o', _manifest_dir.name],
               check=True, capture_output=True)
manifest = json.loads((pathlib.Path(_manifest_dir.name) / 'META-INF/pipeline/polyglot-manifest.json').read_text())
steps = manifest['steps']
job = '123456789012345678901234567890ab'
product = dict(jobId=job, title='Burr Coffee Grinder', brand='Meridian Coffee', price='EUR 129.00',
               badge='SAVE 24%', rating='4.7', specs=['A', 'B', 'C', 'D'],
               frames=[dict(label='Sample', imageUrl='')] * 3, affiliateUrl='https://example.com')
fetched = dict(product=product, images=['', '', ''])
prepared = dict(product=product, slides=['slide-1.png', 'slide-2.png', 'slide-3.png'])
beat = dict(narration='Test narration.', caption='Test caption')
scripted = dict(prepared=prepared, beats=[beat] * 3)
voiced = dict(prepared=prepared, audio='voiceover.wav',
              beats=[dict(beat, startMs=start, endMs=end) for start, end in [(0, 3000), (3000, 11000), (11000, 15000)]])
result = dict(jobId=job, status='storyboard', video='', affiliateUrl='https://example.com', warning='Test double')

expected_by_index = {
    0: dict(jobId=job, productJson=fixture),
    1: product,
    2: fetched,
    4: scripted,
    5: scripted,
    6: voiced,
}
outputs_by_index = {
    0: product,
    1: fetched,
    2: prepared,
    4: scripted,
    5: voiced,
    6: result,
}

seen = []
llm_calls = []
secret = 'local-test-secret'
llm_secret = 'host-only-llm-key-999'
tts_secret = 'tier2-voice-key-777'


class ForeignHost(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def send(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        assert self.path == '/tpf/health', self.path
        self.send({'status': 'OK'})

    def do_POST(self):
        data = self.rfile.read(int(self.headers['content-length']))
        body = json.loads(data)
        signature = '\n'.join(['POST', self.path, self.headers['X-TPF-Worker-Timestamp'],
                               self.headers['X-TPF-Worker-Nonce'], hashlib.sha256(data).hexdigest()])
        assert hmac.compare_digest(self.headers['X-TPF-Worker-Signature'],
                                   hmac.new(secret.encode(), signature.encode(), hashlib.sha256).hexdigest())
        if self.path == '/tpf/connector/auth/challenge':
            challenge = body['challenge']
            proof = hmac.new(secret.encode(), f'tpf-connector-listener-auth-v1\n{challenge}'.encode(),
                             hashlib.sha256).hexdigest()
            self.send(dict(status='OK', challenge=challenge, proof=proof))
            return

        step = next(s for s in steps if s.get('endpointPath') == self.path)
        index = step['stepIndex']
        seen.append(step['stepId'])
        if index in (0, 4):
            # Pure function stages: ZERO secrets ever delivered
            assert body['stepIndex'] == index and body['payload'] == expected_by_index[index], (index, body)
            assert 'secrets' not in body
            assert llm_secret not in data.decode('utf-8')
            self.send(dict(status='OK', outputTypeId=step['outputCanonicalTypeId'], payload=outputs_by_index[index]))
        else:
            # Tier-2 media connectors
            assert body['input'] == expected_by_index[index], (index, body.keys())
            if index == 1:
                self.send(dict(outcome='FOUND', payload=outputs_by_index[index]))
            else:
                assert body['dispatchIdentity']['providerIdempotencyKey']
                self.send(dict(outcome='SUCCEEDED', payload=outputs_by_index[index], providerReference=f'job/{index}'))


class Tier1LlmMock(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_POST(self):
        assert self.path == '/v1/chat/completions', self.path
        data = self.rfile.read(int(self.headers['content-length']))
        req = json.loads(data)
        auth = self.headers.get('Authorization', '')
        if test_without_credentials:
            assert auth == '', auth
        else:
            assert auth == f'Bearer {llm_secret}', auth
        # Trusted carryField 'prepared' must be excluded from model-facing schema
        schema_props = req['response_format']['json_schema']['schema']['properties']
        assert 'prepared' not in schema_props, schema_props
        assert 'beats' in schema_props, schema_props
        # Prompt projection ('promptPath: product') should not leak internal slide names
        user_msg = [m['content'] for m in req['messages'] if m['role'] == 'user'][0]
        assert 'Burr Coffee Grinder' in user_msg and 'slide-1.png' not in user_msg, user_msg
        llm_calls.append(req)
        # Attempt to forge 'prepared'; TPF's carryFields must overwrite with trusted input!
        model_json = json.dumps(dict(prepared=dict(forged=True), beats=[beat] * 3))
        reply = json.dumps(dict(choices=[dict(message=dict(role='assistant', content=model_json))])).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)


foreign_host = ThreadingHTTPServer(('127.0.0.1', 0), ForeignHost)
llm_mock = ThreadingHTTPServer(('127.0.0.1', 0), Tier1LlmMock)
Thread(target=foreign_host.serve_forever, daemon=True).start()
Thread(target=llm_mock.serve_forever, daemon=True).start()

with tempfile.TemporaryDirectory(prefix='product-video-boundary-') as scratch:
    scratch = pathlib.Path(scratch)
    runtime_pipeline = scratch / 'pipeline.tpl'
    source = (root / 'pipeline.tpl').read_text(encoding='utf-8')
    for key, value in {'protocol': 'openai', 'baseUri': f'http://127.0.0.1:{llm_mock.server_port}/v1',
                       'model': 'product-video-test'}.items():
        source, count = re.subn(rf'^([ \t]*{key}[ \t]*=[ \t]*).*,$',
                                lambda m: m.group(1) + json.dumps(value) + ',', source, count=1, flags=re.M)
        assert count == 1, f'Could not set {key} in runtime pipeline.tpl'
    runtime_pipeline.write_text(source, encoding='utf-8')

    help_text = subprocess.run([*tpf_cmd, 'dev', '--help'], capture_output=True, text=True, check=False).stdout
    supports_replay = '--replay-dir' in help_text

    host_url = f'http://127.0.0.1:{foreign_host.server_port}'
    args = [*tpf_cmd, 'dev', '-p', str(runtime_pipeline), '--function-host', host_url,
            '--connector-host', host_url, '--port', '0', '--max-retries', '0',
            '--data-dir', str(scratch / 'dev-state')]
    if supports_replay:
        args += ['--replay-dir', str(scratch / 'replay')]
    if not test_without_credentials:
        args += ['--connector-secret', f'llm-api-key={llm_secret}',
                 '--connector-secret', f'elevenlabs-api-key={tts_secret}']

    log = scratch / 'engine.log'
    with log.open('wb') as stdout:
        proc = subprocess.Popen(args, cwd=root, env={**os.environ, 'TPF_DEV_SECRET': secret},
                                stdout=stdout, stderr=stdout)
    try:
        deadline = time.monotonic() + 20
        while True:
            ready = next((line for line in log.read_text().splitlines() if line.startswith('READY ')), None)
            if ready:
                break
            if proc.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError('tpf dev did not become ready')
            time.sleep(.1)
        base = f'http://127.0.0.1:{ready.split()[1]}'
        with urlopen(base + '/health', timeout=2) as reply:
            health = json.load(reply)
            assert health['status'] == 'UP', health
            if supports_replay:
                assert health['replayEnabled'] is True, health

        request = Request(base + '/runs', json.dumps(dict(
            tenantId='default', executionKey=job, payload=expected_by_index[0])).encode(),
            {'Content-Type': 'application/json'})
        with urlopen(request, timeout=30) as reply:
            run = json.load(reply)
        assert run['status'] == 'SUCCEEDED' and run['result'] == result, run

        expected_foreign = [s['stepId'] for s in steps if s.get('endpointPath')]
        assert seen == expected_foreign, (seen, expected_foreign)
        assert len(llm_calls) == 1, f'Expected 1 Tier-1 llm.query call, got {len(llm_calls)}'

        # Duplicate executionKey must not re-dispatch ANY stage (neither Tier-1 LLM nor Tier-2/function)
        with urlopen(request, timeout=10) as reply:
            duplicate = json.load(reply)
        assert duplicate['executionId'] == run['executionId'] and duplicate['result'] == result, duplicate
        assert len(seen) == len(expected_foreign), 'Duplicate admission dispatched foreign steps again'
        assert len(llm_calls) == 1, 'Duplicate admission dispatched Tier-1 llm.query again'
        print('PASS tpf dev executed all 7 stages (2 pure functions + 1 Tier-1 llm.query + 4 Tier-2 media) with zero duplicate dispatch.')

        if supports_replay:
            files = list((scratch / 'replay').glob('*.json'))
            assert len(files) == 1, f'Expected one native replay, found {len(files)}'
            replay = json.loads(files[0].read_text())
            names = [step['authoredName'] for step in steps]
            assert replay['pipeline'] == manifest['pipelineId'] and replay['status'] == 'completed'
            assert [step['step'] for step in replay['topology']['steps']] == names
            assert [(edge['from'], edge['to']) for edge in replay['topology']['transitions']] == list(zip(names, names[1:]))
            events = {(event.get('step'), event.get('event')) for event in replay['events']}
            assert {(name, event) for name in names for event in ('start', 'emit', 'success')} <= events
            if path := os.getenv('VERIFY_REPLAY_OUTPUT'):
                pathlib.Path(path).write_bytes(files[0].read_bytes())
            print('PASS one native replay with all seven stages and six transitions.')
    except Exception:
        print(log.read_text())
        raise
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        foreign_host.shutdown()
        llm_mock.shutdown()
