import { spawn } from 'node:child_process';
import type { ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { closeSync, existsSync, mkdirSync, openSync, readFileSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { basename, join } from 'node:path';
import { PROJECT_ROOT, SHARED_ROOT, setting } from '../settings.ts';
import { request } from './net.ts';
import { executable, run } from './process.ts';
import { createWebServer } from './web.ts';

const MEDIA_ENVIRONMENT = [
  'PATH', 'LANG', 'TMPDIR', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'NODE_EXTRA_CA_CERTS',
  'TTS_DRIVER', 'ELEVENLABS_VOICE_ID', 'ELEVENLABS_MODEL',
  'OLLAMA_BASE_URL', 'OLLAMA_TTS_BASE_URL', 'OLLAMA_TTS_MODEL', 'OLLAMA_TTS_VOICE',
  'IMAGE_HOST_ALLOWLIST', 'FFMPEG_BIN', 'FFPROBE_BIN', 'FONT_PATH', 'DISPLAY_FONT_PATH',
];

interface LlmConfig {
  readonly protocol: string;
  readonly baseUri: string;
  readonly model: string;
}

const pick = (...names: string[]): Record<string, string> =>
  Object.fromEntries(names.filter((name) => process.env[name] !== undefined).map((name) => [name, process.env[name] as string]));

const sleep = (ms: number): Promise<void> => new Promise((resolvePromise) => setTimeout(resolvePromise, ms));

/** The tpf CLI, or the command in TPF_BIN (for example a locally built CLI). */
export function tpfCommand(): string[] {
  const command = setting('TPF_BIN', 'tpf').trim().split(/\s+/).filter(Boolean);
  const resolved = command.length > 0 ? executable(command[0]) : null;
  if (resolved === null) {
    throw new Error('Install tpf and add it to PATH, or set TPF_BIN.');
  }
  return [resolved, ...command.slice(1)];
}

function availablePort(): Promise<number> {
  return new Promise((resolvePromise, reject) => {
    const probe = createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const address = probe.address();
      probe.close(() => (address !== null && typeof address === 'object' ? resolvePromise(address.port)
        : reject(new Error('Could not bind an internal loopback port.'))));
    });
  });
}

/** Copy the shared pipeline.tpl, pointing the llm.query connector at the configured provider. */
function writeRuntimePipeline(directory: string, llm: LlmConfig): string {
  let source: string;
  try {
    source = readFileSync(join(SHARED_ROOT, 'pipeline.tpl'), 'utf8');
  } catch (error) {
    throw new Error('Could not read pipeline.tpl.', { cause: error });
  }
  for (const key of ['protocol', 'baseUri', 'model'] as const) {
    const assignment = new RegExp(`^([ \t]*${key}[ \t]*=[ \t]*).*,$`, 'm');
    if (!assignment.test(source)) throw new Error(`Could not set ${key} in runtime pipeline.tpl.`);
    source = source.replace(assignment, (_match, prefix: string) => prefix + JSON.stringify(llm[key]) + ',');
  }
  const target = join(directory, 'pipeline.tpl');
  writeFileSync(target, source);
  return target;
}

/** Starts the two Node hosts, an optional mock LLM and `tpf dev`, then waits until TPF is healthy. */
export class Runtime {
  #children: ChildProcess[] = [];

  async start(directory: string): Promise<string> {
    const tpf = tpfCommand();
    if (!existsSync(join(PROJECT_ROOT, 'generated', 'host.ts'))) {
      throw new Error('Run bin/build before starting the demo.');
    }
    mkdirSync(directory, { recursive: true });
    const ports: number[] = [];
    while (ports.length < 4) {
      const port = await availablePort();
      if (!ports.includes(port)) {
        ports.push(port);
      }
    }
    const [webPort, functionPort, connectorPort, mockLlmPort] = ports;
    const secret = randomBytes(32).toString('hex');
    const hostScript = join(PROJECT_ROOT, 'bin', 'function-host.ts');

    // 1. Pure function host: zero API keys, zero media settings.
    this.#spawn([process.execPath, hostScript], join(directory, 'node-host.log'), {
      ...pick('PATH', 'LANG'),
      VIDEO_FUNCTION_PORT: String(functionPort),
      VIDEO_FUNCTION_SECRET: secret,
    });

    // 2. Tier-2 media connector host: images, artwork, ElevenLabs and FFmpeg only (no LLM keys).
    this.#spawn([process.execPath, hostScript, 'connector'], join(directory, 'connector-host.log'), {
      ...pick(...MEDIA_ENVIRONMENT),
      VIDEO_CONNECTOR_PORT: String(connectorPort),
      VIDEO_CONNECTOR_SECRET: secret,
    });

    // 3. Point TPF's built-in llm.query at Ollama, OpenAI, Anthropic or the offline mock.
    const [llm, llmApiKey] = this.#resolveLlmDriver(directory, mockLlmPort);
    const runtimePipeline = writeRuntimePipeline(directory, llm);

    let supportsReplay = false;
    try {
      supportsReplay = (await run([...tpf, 'dev', '--help'], PROJECT_ROOT, 15)).includes('--replay-dir');
    } catch {
      supportsReplay = false;
    }
    const command = [...tpf, 'dev', '-p', runtimePipeline,
      '--function-host', `http://127.0.0.1:${functionPort}`,
      '--connector-host', `http://127.0.0.1:${connectorPort}`,
      '--data-dir', join(directory, 'dev-state'),
      '--port', String(webPort), '--max-retries', '0'];
    if (supportsReplay) {
      command.push('--replay-dir', join(directory, 'replay'));
    }

    // Host-owned secrets: llm-api-key stays inside TPF (Tier 1); elevenlabs-api-key is scoped to Tier 2.
    const secrets: Record<string, string> = {
      'llm-api-key': llmApiKey,
      'elevenlabs-api-key': setting('TTS_DRIVER', 'elevenlabs') === 'elevenlabs' ? setting('ELEVENLABS_API_KEY') : '',
    };
    for (const [name, value] of Object.entries(secrets)) {
      if (value !== '') {
        command.push('--connector-secret', `${name}=${value}`);
      }
    }
    this.#spawn(command, join(directory, 'engine.log'),
      { TPF_DEV_SECRET: secret, ...pick('PATH', 'HOME', 'LANG', 'TMPDIR', 'JAVA_HOME') });

    const url = `http://127.0.0.1:${webPort}`;
    const deadline = Date.now() + 35_000;
    while (Date.now() < deadline) {
      let health: Record<string, unknown> | null = null;
      try {
        health = JSON.parse((await request(url + '/health', null, {}, 1)).toString('utf8')) as Record<string, unknown>;
      } catch {
        health = null;
      }
      if (health?.status === 'UP') {
        if (supportsReplay && health.replayEnabled !== true) {
          throw new Error(`TPF started without native replay. Check ${directory}/engine.log.`);
        }
        return url;
      }
      if (this.#children.some((child) => child.exitCode !== null || child.signalCode !== null)) {
        throw new Error(`A TPF process exited during startup. Check ${directory}.`);
      }
      await sleep(100);
    }
    throw new Error(`TPF startup timed out. Check ${directory}.`);
  }

  async serve(engineUrl: string, listen: string, log: string): Promise<number> {
    const separator = listen.lastIndexOf(':');
    const host = separator > 0 ? listen.slice(0, separator) : '127.0.0.1';
    const server = createWebServer(engineUrl, log);
    await new Promise<void>((resolvePromise) => server.listen(Number(listen.slice(separator + 1)), host, resolvePromise));
    console.log(`Product Video Generator listening on ${listen}`);
    try {
      return await new Promise<number>((_resolvePromise, reject) => {
        for (const child of this.#children) {
          child.once('exit', () => reject(new Error('A TPF process stopped. Check storage/runtime logs.')));
        }
      });
    } finally {
      server.close();
    }
  }

  async stop(): Promise<void> {
    const running = this.#children.filter((child) => child.exitCode === null && child.signalCode === null);
    await Promise.all(running.reverse().map((child) => new Promise<void>((resolvePromise) => {
      const killer = setTimeout(() => child.kill('SIGKILL'), 5000);
      child.once('exit', () => {
        clearTimeout(killer);
        resolvePromise();
      });
      child.kill('SIGTERM');
    })));
    this.#children = [];
  }

  #resolveLlmDriver(directory: string, mockLlmPort: number): [LlmConfig, string] {
    const driver = setting('LLM_DRIVER', 'ollama').toLowerCase();
    const trimSlash = (value: string): string => value.replace(/\/+$/, '');
    switch (driver) {
      case 'ollama':
        return [{ protocol: 'ollama', baseUri: trimSlash(setting('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')),
          model: setting('OLLAMA_MODEL', 'gemma4:12b-it-qat') }, ''];
      case 'openai':
        return [{ protocol: 'openai', baseUri: trimSlash(setting('OPENAI_BASE_URL', 'https://api.openai.com/v1')),
          model: setting('OPENAI_MODEL', 'gpt-4.1-mini') }, setting('OPENAI_API_KEY')];
      case 'anthropic':
        return [{ protocol: 'anthropic', baseUri: trimSlash(setting('ANTHROPIC_BASE_URL', 'https://api.anthropic.com/v1')),
          model: setting('ANTHROPIC_MODEL', 'claude-sonnet-4-5') }, setting('ANTHROPIC_API_KEY')];
      case 'mock':
        this.#spawn([process.execPath, join(PROJECT_ROOT, 'bin', 'mock-llm-server.ts')], join(directory, 'mock-llm.log'),
          { ...pick('PATH', 'LANG'), MOCK_LLM_PORT: String(mockLlmPort) });
        return [{ protocol: 'openai', baseUri: `http://127.0.0.1:${mockLlmPort}/v1`, model: 'product-video-mock' }, ''];
      default:
        throw new Error(`Unknown LLM_DRIVER '${driver}'. Use ollama, openai, anthropic or mock.`);
    }
  }

  #spawn(argv: string[], log: string, environment: Record<string, string>): ChildProcess {
    const output = openSync(log, 'a');
    try {
      const child = spawn(argv[0], argv.slice(1), { cwd: PROJECT_ROOT, env: environment, stdio: ['ignore', output, output] });
      child.once('error', () => undefined);
      if (child.pid === undefined) {
        throw new Error(`Could not launch ${basename(argv[0])}`);
      }
      this.#children.push(child);
      return child;
    } finally {
      closeSync(output);
    }
  }
}
