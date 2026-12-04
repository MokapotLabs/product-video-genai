from __future__ import annotations

from generated import types as t

_UNITS = {
    'EUR': 'euro', 'USD': 'US dollar', 'GBP': 'British pound',
    'CAD': 'Canadian dollar', 'AUD': 'Australian dollar', 'CHF': 'Swiss franc',
}


class MockScriptAdapter:
    """Deterministic three-beat script used offline and as a fallback when a model drifts."""

    def generate(self, product: t.ProductDetails) -> list[t.ScriptBeat]:
        currency, amount = product.price.split(' ', 1)
        amount = amount[:-3] if amount.endswith('.00') else amount
        price = f'{amount} {_UNITS[currency]}' + ('' if amount == '1' else 's')
        return [
            t.ScriptBeat(narration=f'Meet the {product.title}.', caption=product.frames[0].label),
            t.ScriptBeat(narration='. '.join(product.specs[:3]) + '.', caption=product.specs[3]),
            t.ScriptBeat(narration=f'See the offer at {price}.', caption='See the offer'),
        ]
