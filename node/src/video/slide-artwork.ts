// Vertical 1080 × 1920 slide artwork drawn with Skia (@napi-rs/canvas): a photo layer and a transparent graphics layer.
import { accessSync, constants } from 'node:fs';
import { createCanvas, GlobalFonts } from '@napi-rs/canvas';
import type { Image, SKRSContext2D } from '@napi-rs/canvas';
import type { ProductDetails } from '../../generated/types.ts';
import { setting } from '../settings.ts';
import type { Job } from '../support/job.ts';

const WIDTH = 1080;
const HEIGHT = 1920;
const BACKGROUND = '#171A16';
const INK = '#F5EFE1';
const MUTED = '#C6C7BA';
const ACCENT = '#E2B977';
// Sizes below are typographic points, as in the PHP edition; 1 pt renders as 4/3 px at 96 dpi.
const PX_PER_POINT = 4 / 3;

export type FontStyle = 'display' | 'bold' | 'regular';

const CANDIDATES: Readonly<Record<FontStyle, readonly string[]>> = {
  display: ['DISPLAY_FONT_PATH', '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
    '/System/Library/Fonts/Supplemental/Georgia.ttf'],
  bold: ['FONT_PATH', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/System/Library/Fonts/Supplemental/Arial Bold.ttf'],
  regular: ['FONT_PATH', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/System/Library/Fonts/Supplemental/Arial.ttf'],
};

const registered = new Map<string, string>();

/** The TrueType file for a style, as a path (FFmpeg needs the file too). */
export function font(style: FontStyle): string {
  const [variable, ...paths] = CANDIDATES[style];
  for (const candidate of [setting(variable), ...paths]) {
    if (candidate === '') {
      continue;
    }
    try {
      accessSync(candidate, constants.R_OK);
      return candidate;
    } catch {
      // Try the next candidate.
    }
  }
  throw new Error('Install DejaVu Sans and Serif or configure readable TrueType fonts.');
}

/** A CSS font family registered for a TrueType file path. */
function family(path: string): string {
  let name = registered.get(path);
  if (name === undefined) {
    name = `pv-font-${registered.size}`;
    if (GlobalFonts.registerFromPath(path, name) === null) {
      throw new Error(`Could not load font ${path}.`);
    }
    registered.set(path, name);
  }
  return name;
}

const measurer = createCanvas(1, 1).getContext('2d');

export function textWidth(path: string, pixels: number, label: string): number {
  measurer.font = `${pixels}px "${family(path)}"`;
  return measurer.measureText(label).width;
}

function width(path: string, size: number, label: string): number {
  return textWidth(path, size * PX_PER_POINT, label);
}

function line(ctx: SKRSContext2D, path: string, label: string, x: number, y: number, size: number,
  color: string, max = 860): void {
  if (label === '') {
    return;
  }
  while (size > 14 && width(path, size, label) > max) {
    size--;
  }
  ctx.font = `${size * PX_PER_POINT}px "${family(path)}"`;
  ctx.fillStyle = color;
  ctx.textBaseline = 'alphabetic';
  ctx.fillText(label, x, y);
}

function headline(ctx: SKRSContext2D, display: string, title: string): void {
  const words = title.split(' ');
  let lead = '';
  while (words.length > 1 && width(display, 72, `${lead} ${words[0]}`.trim()) <= 860) {
    lead = `${lead} ${words.shift()}`.trim();
  }
  if (lead === '' || width(display, 72, title) <= 860) {
    line(ctx, display, title, 89, 328, 72, INK, 870);
    return;
  }
  line(ctx, display, lead, 89, 318, 72, INK, 870);
  line(ctx, display, words.join(' '), 89, 422, 72, INK, 870);
}

function drawPhoto(ctx: SKRSContext2D, photo: Image, studio: boolean): void {
  const height = 1060;
  const top = 364;
  ctx.imageSmoothingQuality = 'high';
  if (studio) {
    ctx.drawImage(photo, 0, top, WIDTH, height);
  } else {
    const scale = Math.min(960 / photo.width, height / photo.height);
    const w = Math.max(1, Math.round(photo.width * scale));
    const h = Math.max(1, Math.round(photo.height * scale));
    ctx.drawImage(photo, Math.floor((WIDTH - w) / 2), top + Math.floor((height - h) / 2), w, h);
  }
  // Fade the photo into the background at its top and bottom edges.
  for (const [edge, length, direction] of [[top, 150, 1], [top + height - 1, 240, -1]]) {
    for (let i = 0; i < length; i++) {
      const opacity = (1 - i / length) ** 2;
      const transparency = Math.round(127 * (1 - opacity));
      ctx.fillStyle = `rgba(23, 26, 22, ${1 - transparency / 127})`;
      ctx.fillRect(0, edge + i * direction, WIDTH, 1);
    }
  }
}

export async function writeSlide(product: ProductDetails, index: number, photo: Image | null, studio: boolean,
  job: Job): Promise<string> {
  const shot = createCanvas(WIDTH, HEIGHT);
  const graphics = createCanvas(WIDTH, HEIGHT);
  const shotCtx = shot.getContext('2d');
  const layer = graphics.getContext('2d');
  shotCtx.fillStyle = BACKGROUND;
  shotCtx.fillRect(0, 0, WIDTH, HEIGHT);
  if (photo !== null) {
    drawPhoto(shotCtx, photo, studio);
  }

  const display = font('display');
  const sans = font('regular');
  const bold = font('bold');
  line(layer, bold, product.brand.toUpperCase(), 96, 148, 26, INK);
  layer.fillStyle = ACCENT;
  layer.fillRect(96, 183, 67, 4);
  const title = index === 1 && product.frames[index].label !== product.title ? product.frames[index].label : product.title;
  headline(layer, display, title);

  if (photo === null) {
    line(shotCtx, display, product.specs[index === 2 ? 3 : index], 96, 969, 78, ACCENT);
  }
  if (index === 0) {
    line(layer, bold, `${product.rating} / 5`, 96, 1460, 44, INK, 245);
    line(layer, sans, 'Customer rating', 96, 1510, 24, MUTED);
  } else if (index === 2) {
    const [currency, amount] = product.price.split(' ', 2);
    const symbol = ({ EUR: '€', USD: '$', GBP: '£' } as Record<string, string>)[currency];
    line(layer, display, symbol === undefined ? product.price : symbol + amount, 96, 1468, 92, INK, 750);
    line(layer, bold, product.badge, 102, 1532, 24, ACCENT);
  }

  const number = index + 1;
  try {
    job.write(`shot-${number}.jpg`, await shot.encode('jpeg', 94));
    job.write(`graphics-${number}.png`, await graphics.encode('png', { compressionLevel: 3 }));
  } catch (error) {
    throw new Error('Could not encode video layers.', { cause: error });
  }
  shotCtx.drawImage(graphics, 0, 0);
  if (index === 1) {
    product.specs.slice(0, 3).forEach((spec, i) => line(shotCtx, bold, spec, 96, 1400 + 62 * i, 29, INK, 840));
  }
  const slide = `slide-${number}.png`;
  try {
    job.write(slide, await shot.encode('png', { compressionLevel: 3 }));
  } catch (error) {
    throw new Error('Could not encode storyboard slide.', { cause: error });
  }
  return slide;
}
