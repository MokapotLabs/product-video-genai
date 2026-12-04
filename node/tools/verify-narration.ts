// Fast checks for narration timing, script validation and a non-coffee fixture (no TPF needed).
import type { ScriptBeat } from '../generated/types.ts';
import { mockScript } from '../src/adapter/mock-script.ts';
import { decode } from '../src/adapter/script-format.ts';
import { ingestAndValidateProduct } from '../src/pipeline/ingest-and-validate-product.ts';
import { validateShortScript } from '../src/pipeline/validate-short-script.ts';
import { SAMPLE_RATE, editBeat, wave } from '../src/video/narration-audio.ts';

function check(valid: boolean, message: string): void {
  if (!valid) {
    throw new Error(message);
  }
}

const silence = (ms: number): Buffer => Buffer.alloc(Math.floor(ms * SAMPLE_RATE / 1000) * 2);
const repeat = (sample: number, count: number): Buffer => {
  const buffer = Buffer.alloc(count * 2);
  for (let i = 0; i < count; i++) buffer.writeInt16LE(sample, i * 2);
  return buffer;
};

const speech = Buffer.concat([repeat(1500, 26460), silence(180), repeat(1500, 17640)]);
const softEnding = repeat(120, 1764);
const raw = Buffer.concat([silence(600), speech, softEnding, silence(3300)]);
const beat = editBeat(raw, false);
const last = editBeat(raw, true);

const expectedStart = Buffer.concat([silence(40), speech, softEnding]);
check(beat.subarray(0, expectedStart.length).equals(expectedStart), 'Trim changed speech, an internal pause, or a quiet word ending.');
check(beat.length === silence(1400).length, 'Inter-beat silence was not shortened.');
check(last.length === silence(1600).length, 'Closing beat lost its end hold.');
const audio = wave(Buffer.concat([beat, last]));
check(audio.subarray(0, 4).toString('latin1') === 'RIFF' && audio.subarray(44).equals(Buffer.concat([beat, last])),
  'WAV payload differs from the edited beats.');
check(audio.readUInt32LE(40) === beat.length + last.length, 'WAV data size is incorrect.');

const fixture = {
  title: 'Rechargeable Desk Lamp', brand: 'Beacon', currency: 'GBP',
  price: '39.00', originalPrice: '49.00', rating: 4.5,
  specs: ['Three dimming levels', 'USB-C charging', 'Adjustable arm', 'Amber light mode'],
  affiliateUrl: 'https://example.com/products/beacon-desk-lamp',
};
const details = ingestAndValidateProduct({ jobId: 'a'.repeat(32), productJson: JSON.stringify(fixture) });
check(details.price === 'GBP 39.00' && details.badge === 'SAVE 20%' && details.rating === '4.5', 'Unexpected price, badge or rating.');
const beats = mockScript(details);
check(beats[0].narration === 'Meet the Rechargeable Desk Lamp.', 'The opening must use the supplied product title.');
check(beats[1].narration.includes('USB-C charging'), 'The product features must come from the fixture.');
check(beats[2].narration === 'See the offer at 39 British pounds.', 'The closing line must use the fixture price and currency.');
const encoded = { beats: beats.map((b) => ({ narration: b.narration, caption: b.caption })) };
check(decode(JSON.stringify(encoded)).length === 3, 'Expected three valid beats.');
encoded.beats[2].narration = 'See the offer at';
let rejected = false;
try {
  decode(JSON.stringify(encoded));
} catch (error) {
  rejected = true;
  check(error instanceof Error && error.message === 'Invalid script beat text.', 'Unexpected error for an unfinished beat.');
}
check(rejected, 'An unfinished closing line was accepted.');

const prepared = { product: details, slides: ['slide-1.png', 'slide-2.png', 'slide-3.png'] };
const validated = validateShortScript({ prepared, beats });
check(validated.beats[0].narration === beats[0].narration, 'Valid beats must pass validateShortScript unchanged.');
const broken: ScriptBeat[] = [{ narration: 'Unfinished', caption: 'Bad' }, beats[1], beats[2]];
const recovered = validateShortScript({ prepared, beats: broken });
check(recovered.beats[0].narration === beats[0].narration,
  'validateShortScript must fall back deterministically when model output drifts.');
console.log('PASS narration timing, script validation and non-coffee fixture');
