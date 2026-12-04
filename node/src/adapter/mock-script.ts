import type { ProductDetails, ScriptBeat } from '../../generated/types.ts';

const UNITS: Readonly<Record<string, string>> = {
  EUR: 'euro', USD: 'US dollar', GBP: 'British pound',
  CAD: 'Canadian dollar', AUD: 'Australian dollar', CHF: 'Swiss franc',
};

/** Deterministic three-beat script used offline and as a fallback when a model drifts. */
export function mockScript(product: ProductDetails): ScriptBeat[] {
  const [currency, rawAmount] = product.price.split(' ', 2);
  const amount = rawAmount.endsWith('.00') ? rawAmount.slice(0, -3) : rawAmount;
  const price = `${amount} ${UNITS[currency]}` + (amount === '1' ? '' : 's');
  return [
    { narration: `Meet the ${product.title}.`, caption: product.frames[0].label },
    { narration: product.specs.slice(0, 3).join('. ') + '.', caption: product.specs[3] },
    { narration: `See the offer at ${price}.`, caption: 'See the offer' },
  ];
}
