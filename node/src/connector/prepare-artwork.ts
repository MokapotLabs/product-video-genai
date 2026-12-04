import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { loadImage } from '@napi-rs/canvas';
import type { Image } from '@napi-rs/canvas';
import type { FetchedProduct, PreparedProduct } from '../../generated/types.ts';
import { SHARED_ROOT } from '../settings.ts';
import { Job } from '../support/job.ts';
import type { StageTelemetry } from '../support/telemetry.ts';
import { writeSlide } from '../video/slide-artwork.ts';

const STUDIOS: Readonly<Record<string, string>> = {
  'Meridian Coffee|Burr Coffee Grinder': 'meridian',
  'Breakline|Drift 138 Kiteboard': 'breakline',
  'Vela Padel|Arc Carbon Padel Racket': 'vela',
};

async function open(path: string): Promise<Image | null> {
  try {
    return await loadImage(await readFile(path));
  } catch {
    return null;
  }
}

export async function prepareArtwork(fetched: FetchedProduct, event: StageTelemetry): Promise<PreparedProduct> {
  const product = fetched.product;
  const job = new Job(product.jobId);
  const studio = STUDIOS[`${product.brand}|${product.title}`];
  const slides: string[] = [];
  const sources: string[] = [];
  for (const [index, source] of fetched.images.entries()) {
    let photo: Image | null = null;
    if (source === `source-${index}.image`) {
      photo = await open(job.path(source));
      if (photo === null) {
        event.warning = 'A fetched image could not be decoded. Using fallback artwork.';
      }
    }
    const sample = photo === null && studio !== undefined;
    if (sample) {
      photo = await open(join(SHARED_ROOT, 'fixtures', studio, `shot-${index + 1}.jpg`));
    }
    sources.push(photo === null ? 'type' : (sample ? 'studio' : 'product'));
    slides.push(await writeSlide(product, index, photo, sample, job));
  }
  event.adapter = new Set(sources).size === 1 ? `canvas-${sources[0]}` : 'canvas-mixed-artwork';
  return { product, slides };
}
