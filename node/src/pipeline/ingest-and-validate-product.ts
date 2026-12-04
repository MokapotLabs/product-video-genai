// Pure validation of affiliate product JSON: no network, no disk and no credentials.
import { TpfBusinessRejectionError } from '../../generated/types.ts';
import type { Frame, ProductDetails, VideoRequest } from '../../generated/types.ts';

const CURRENCIES = ['EUR', 'USD', 'GBP', 'CAD', 'AUD', 'CHF'];
const CONTROL = /[\x00-\x1F\x7F]/;
const PHP_TRIM = /^[ \t\n\r\0\x0B]+|[ \t\n\r\0\x0B]+$/g;

function reject(message: string): never {
  throw new TpfBusinessRejectionError('INVALID_PRODUCT', message);
}

function phpTrim(value: string): string {
  return value.replace(PHP_TRIM, '');
}

function label(value: unknown, field: string, max: number): string {
  if (typeof value !== 'string' || phpTrim(value) === '' || Buffer.byteLength(phpTrim(value)) > max || CONTROL.test(value)) {
    reject(`${field} must be a single line of up to ${max} bytes.`);
  }
  return phpTrim(value);
}

function cents(amount: unknown): number {
  const parts = (typeof amount === 'string' || typeof amount === 'number')
    ? /^(0|[1-9][0-9]{0,6})(?:\.([0-9]{1,2}))?$/.exec(String(amount)) : null;
  if (parts === null) {
    reject('Prices must be nonnegative amounts with at most two decimal places.');
  }
  return Number(parts[1]) * 100 + Number((parts[2] ?? '').padEnd(2, '0'));
}

function url(value: unknown): string {
  const message = 'Product and image URLs must use HTTPS and omit credentials.';
  if (typeof value !== 'string' || value.length > 2048 || !/^[\x21-\x7E]+$/.test(value)) {
    reject(message);
  }
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    reject(message);
  }
  if (parsed.protocol !== 'https:' || parsed.hostname === '' || parsed.username !== '' || parsed.password !== '') {
    reject(message);
  }
  return value;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/** Round half away from zero to one decimal place, like PHP's number_format. */
function oneDecimal(value: number): string {
  return (Math.sign(value) * Math.round(Math.abs(value) * 10 + 1e-9) / 10).toFixed(1);
}

export function ingestAndValidateProduct(request: VideoRequest): ProductDetails {
  let data: unknown;
  try {
    data = JSON.parse(request.productJson);
  } catch {
    reject('Provide a valid product JSON object.');
  }
  if (!isObject(data)) {
    reject('Provide a product JSON object.');
  }
  const title = label(data.title, 'title', 72);
  const brand = label(data.brand, 'brand', 38);
  const currency = label(data.currency, 'currency', 3).toUpperCase();
  if (!CURRENCIES.includes(currency)) {
    reject('currency must be EUR, USD, GBP, CAD, AUD or CHF.');
  }
  const price = cents(data.price);
  const original = cents(data.originalPrice ?? data.price);
  const percent = original > price ? Math.floor(((original - price) * 100 + Math.floor(original / 2)) / original) : 0;
  const rating = data.rating;
  if (typeof rating !== 'number' || rating < 0 || rating > 5) {
    reject('rating must be a number from 0 to 5.');
  }
  const specs = data.specs;
  if (!Array.isArray(specs) || specs.length !== 4) {
    reject('Provide four specs.');
  }
  const frames: unknown = data.frames ?? Array.from({ length: 3 }, () => ({ label: title }));
  if (!Array.isArray(frames) || frames.length !== 3) {
    reject('Provide three frames or omit frames to generate slides.');
  }
  return {
    jobId: request.jobId,
    title,
    brand,
    price: `${currency} ${Math.floor(price / 100)}.${String(price % 100).padStart(2, '0')}`,
    badge: percent > 0 ? `SAVE ${percent}%` : '',
    rating: oneDecimal(rating),
    specs: specs.map((spec) => label(spec, 'spec', 40)),
    frames: frames.map((frame): Frame => {
      if (!isObject(frame)) {
        reject('Each frame must be an object with a label and optional imageUrl.');
      }
      return {
        label: label(frame.label, 'frame label', 45),
        imageUrl: frame.imageUrl !== undefined && frame.imageUrl !== null ? url(frame.imageUrl) : '',
      };
    }),
    affiliateUrl: url(data.affiliateUrl),
  };
}
