import { lookup } from 'node:dns/promises';
import { request as httpsRequest } from 'node:https';
import type { LookupFunction } from 'node:net';
import { loadImage } from '@napi-rs/canvas';
import type { FetchedProduct, ProductDetails } from '../../generated/types.ts';
import { setting } from '../settings.ts';
import { Job } from '../support/job.ts';
import type { StageTelemetry } from '../support/telemetry.ts';

const MAX_BYTES = 5_000_000;

/** Public, routable IPv4 only: refuses loopback, private, link-local, shared, documentation and multicast ranges. */
function isGlobalIpv4(address: string): boolean {
  const [a, b, c] = address.split('.').map(Number);
  return !(a === 0 || a === 10 || a === 127 || a >= 224
    || (a === 100 && b >= 64 && b <= 127) || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31)
    || (a === 192 && b === 0 && (c === 0 || c === 2)) || (a === 192 && b === 168) || (a === 198 && (b === 18 || b === 19))
    || (a === 198 && b === 51 && c === 100) || (a === 203 && b === 0 && c === 113));
}

function imageType(bytes: Buffer): 'jpeg' | 'png' | 'webp' | null {
  if (bytes.length > 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return 'jpeg';
  if (bytes.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return 'png';
  if (bytes.subarray(0, 4).toString('latin1') === 'RIFF' && bytes.subarray(8, 12).toString('latin1') === 'WEBP') return 'webp';
  return null;
}

/** GET over HTTPS to a pre-validated address while still verifying the certificate for the real host name. */
function pinnedGet(url: URL, address: string): Promise<Buffer | null> {
  const pinned: LookupFunction = (_hostname, options, callback) => {
    if (options.all) {
      callback(null, [{ address, family: 4 }]);
    } else {
      callback(null, address, 4);
    }
  };
  return new Promise((resolvePromise) => {
    const outgoing = httpsRequest(url, {
      method: 'GET', lookup: pinned, agent: false, timeout: 4000,
      headers: { Accept: 'image/jpeg, image/png, image/webp' },
    }, (reply) => {
      if ((reply.statusCode ?? 0) < 200 || (reply.statusCode ?? 0) >= 300) {
        reply.resume();
        resolvePromise(null);
        return;
      }
      const chunks: Buffer[] = [];
      let size = 0;
      reply.on('data', (chunk: Buffer) => {
        size += chunk.length;
        if (size > MAX_BYTES) {
          outgoing.destroy();
          resolvePromise(null);
          return;
        }
        chunks.push(chunk);
      });
      reply.on('end', () => resolvePromise(Buffer.concat(chunks)));
      reply.on('error', () => resolvePromise(null));
    });
    outgoing.on('timeout', () => outgoing.destroy());
    outgoing.on('error', () => resolvePromise(null));
    outgoing.end();
  });
}

async function fetchImage(raw: string): Promise<Buffer | null> {
  const url = new URL(raw);
  const host = url.hostname.toLowerCase();
  const allowed = setting('IMAGE_HOST_ALLOWLIST').toLowerCase().split(',').map((entry) => entry.trim());
  if (host === '' || !allowed.includes(host) || !/^[a-z0-9][a-z0-9.-]+$/.test(host) || !['', '443'].includes(url.port)) {
    return null;
  }
  let addresses: string[];
  try {
    addresses = [...new Set((await lookup(host, { family: 4, all: true })).map((entry) => entry.address))];
  } catch {
    return null;
  }
  for (const address of addresses) {
    if (!isGlobalIpv4(address)) {
      continue;
    }
    const bytes = await pinnedGet(url, address);
    if (bytes === null || imageType(bytes) === null) {
      return null;
    }
    try {
      const image = await loadImage(bytes);
      return image.width * image.height > 12_000_000 ? null : bytes;
    } catch {
      return null;
    }
  }
  return null;
}

/** Fetch optional product photos from allow-listed HTTPS hosts; never fail the job over a photo. */
export async function productImageQuery(product: ProductDetails, event: StageTelemetry): Promise<FetchedProduct> {
  const job = new Job(product.jobId);
  job.initialize();
  const images: string[] = [];
  event.adapter = 'bundled-or-supplied';
  for (const [index, frame] of product.frames.entries()) {
    let name = '';
    if (frame.imageUrl !== '') {
      event.adapter = 'https';
      const bytes = await fetchImage(frame.imageUrl);
      if (bytes === null) {
        event.warning = 'One or more product images could not be fetched. Using fallback artwork.';
      } else {
        name = `source-${index}.image`;
        job.write(name, bytes);
      }
    }
    images.push(name);
  }
  return { product, images };
}
