#!/usr/bin/env node
// Tiny loopback OpenAI-compatible mock, used only when LLM_DRIVER=mock (for example demo:verify).
// Offline runs still exercise TPF's real Tier-1 llm.query connector end to end, with no API spend.
import { createServer } from 'node:http';
import type { ProductDetails } from '../generated/types.ts';
import { mockScript } from '../src/adapter/mock-script.ts';
import { setting } from '../src/settings.ts';

const port = Number(setting('MOCK_LLM_PORT', '0'));
if (!(port > 0)) {
  console.error('MOCK_LLM_PORT must be set.');
  process.exit(1);
}

createServer(async (req, res) => {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(chunk as Buffer);
  }
  let status = 200;
  let payload: unknown;
  try {
    const request = JSON.parse(Buffer.concat(chunks).toString('utf8')) as { messages?: { role?: string; content?: unknown }[] };
    const user = (request.messages ?? []).filter((m) => m.role === 'user' && typeof m.content === 'string').at(-1);
    const data = JSON.parse(String(user?.content ?? '')) as Record<string, unknown>;
    const product: ProductDetails = {
      jobId: String(data.jobId ?? ''), title: String(data.title ?? ''), brand: String(data.brand ?? ''),
      price: String(data.price ?? 'EUR 0.00'), badge: String(data.badge ?? ''), rating: String(data.rating ?? '0.0'),
      specs: ((data.specs ?? []) as unknown[]).map(String),
      frames: ((data.frames ?? []) as Record<string, unknown>[]).map((f) => ({ label: String(f.label ?? ''), imageUrl: String(f.imageUrl ?? '') })),
      affiliateUrl: String(data.affiliateUrl ?? ''),
    };
    const content = JSON.stringify({ beats: mockScript(product) });
    payload = { choices: [{ message: { role: 'assistant', content } }] };
  } catch (error) {
    status = 400;
    payload = { error: error instanceof Error ? error.message : String(error) };
  }
  const body = JSON.stringify(payload);
  res.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body), Connection: 'close' });
  res.end(body);
}).listen(port, '127.0.0.1');
