// Browser UI and JSON API for the Node edition, served by node:http.
import { randomBytes } from 'node:crypto';
import { createReadStream, createWriteStream, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import type { IncomingMessage, Server, ServerResponse } from 'node:http';
import { extname, join } from 'node:path';
import { SHARED_ROOT } from '../settings.ts';
import { MAX_INPUT, submit } from './generation.ts';
import { Job } from './job.ts';

const SAMPLES: Readonly<Record<string, string>> = {
  '/sample.json': 'coffee-grinder.json',
  '/samples/coffee-grinder.json': 'coffee-grinder.json',
  '/samples/kiteboard.json': 'kiteboard.json',
  '/samples/padel-racket.json': 'padel-racket.json',
};
const OUTPUT = /^\/output\/([a-f0-9]{32})\/(video\.mp4|slide-[1-3]\.png|captions\.srt|render\.sh|voiceover\.wav|storyboard\.json|telemetry\.jsonl)$/;
const MIME: Readonly<Record<string, string>> = { '.mp4': 'video/mp4', '.wav': 'audio/wav', '.png': 'image/png', '.json': 'application/json' };

function json(res: ServerResponse, body: unknown, status: number, headers: Record<string, string> = {}): void {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    'X-Content-Type-Options': 'nosniff', 'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store', 'Content-Length': Buffer.byteLength(payload), ...headers,
  });
  res.end(payload);
}

function file(res: ServerResponse, path: string, mime: string): void {
  const payload = readFileSync(path);
  res.writeHead(200, { 'X-Content-Type-Options': 'nosniff', 'Content-Type': mime, 'Content-Length': payload.length });
  res.end(payload);
}

function media(req: IncomingMessage, res: ServerResponse, path: string, head: boolean): void {
  const size = statSync(path).size;
  if (size === 0) {
    json(res, { error: 'Media unavailable.' }, 404);
    return;
  }
  let start = 0;
  let end = size - 1;
  let status = 200;
  const range = req.headers.range ?? '';
  if (range !== '') {
    const match = /^bytes=([0-9]{0,15})-([0-9]{0,15})$/.exec(range);
    if (match === null || (match[1] === '' && (match[2] === '' || Number(match[2]) === 0))) {
      json(res, { error: 'Invalid byte range.' }, 416, { 'Content-Range': `bytes */${size}` });
      return;
    }
    if (match[1] === '') {
      start = Math.max(0, size - Number(match[2]));
    } else {
      start = Number(match[1]);
      if (match[2] !== '') {
        end = Math.min(end, Number(match[2]));
      }
    }
    if (start > end) {
      json(res, { error: 'Byte range is outside the media file.' }, 416, { 'Content-Range': `bytes */${size}` });
      return;
    }
    status = 206;
  }
  res.writeHead(status, {
    'X-Content-Type-Options': 'nosniff', 'Accept-Ranges': 'bytes',
    ...(status === 206 ? { 'Content-Range': `bytes ${start}-${end}/${size}` } : {}),
    'Content-Type': MIME[extname(path)] ?? 'text/plain; charset=utf-8', 'Content-Length': end - start + 1,
  });
  if (head) {
    res.end();
    return;
  }
  createReadStream(path, { start, end }).pipe(res);
}

async function readBody(req: IncomingMessage, limit: number): Promise<string | null> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    size += (chunk as Buffer).length;
    if (size > limit) {
      return null;
    }
    chunks.push(chunk as Buffer);
  }
  return Buffer.concat(chunks).toString('utf8');
}

async function generate(req: IncomingMessage, res: ServerResponse, engineUrl: string): Promise<void> {
  if (req.method !== 'POST') {
    json(res, { error: 'Use POST for generation.' }, 405, { Allow: 'POST' });
    return;
  }
  const contentType = (req.headers['content-type'] ?? '').toLowerCase().split(';', 1)[0].trim();
  if (contentType !== 'application/json') {
    json(res, { error: 'Send application/json.' }, 415);
    return;
  }
  const body = await readBody(req, MAX_INPUT);
  if (body === null) {
    json(res, { error: 'Product JSON exceeds 16 KiB.' }, 413);
    return;
  }
  try {
    const result = await submit(body, new Job(randomBytes(16).toString('hex')), engineUrl);
    json(res, result, result.status === 'invalid' ? 422 : result.status === 'failed' ? 502 : 200);
  } catch {
    json(res, { error: 'Could not process the request.' }, 500);
  }
}

export function createWebServer(engineUrl: string, log: string): Server {
  const access = createWriteStream(log, { flags: 'a' });
  return createServer((req, res) => {
    const method = req.method ?? 'GET';
    const path = new URL(req.url ?? '/', 'http://localhost').pathname;
    res.on('finish', () => access.write(`${req.socket.remoteAddress} - "${method} ${path}" ${res.statusCode}\n`));
    if (path === '/' && method === 'GET') {
      file(res, join(SHARED_ROOT, 'web', 'demo.html'), 'text/html; charset=utf-8');
    } else if (path === '/health' && method === 'GET') {
      json(res, { status: 'ok' }, 200);
    } else if (SAMPLES[path] !== undefined && method === 'GET') {
      file(res, join(SHARED_ROOT, 'fixtures', SAMPLES[path]), 'application/json');
    } else if (path === '/api/v1/videos/generate') {
      void generate(req, res, engineUrl);
    } else {
      const match = OUTPUT.exec(path);
      if ((method === 'GET' || method === 'HEAD') && match !== null) {
        const target = new Job(match[1]).path(match[2]);
        try {
          if (statSync(target).isFile()) {
            media(req, res, target, method === 'HEAD');
            return;
          }
        } catch {
          // Fall through to 404.
        }
      }
      json(res, { error: 'Not found.' }, 404);
    }
  });
}
