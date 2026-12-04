<?php
declare(strict_types=1);

namespace ProductVideo\Adapter;

use Tpf\ProductVideo\{ProductDetails, ScriptBeat};

final class MockScriptAdapter
{
    /** @return list<ScriptBeat> */
    public function generate(ProductDetails $product): array
    {
        [$currency, $amount] = explode(' ', $product->price, 2);
        $amount = str_ends_with($amount, '.00') ? substr($amount, 0, -3) : $amount;
        $unit = match ($currency) {
            'EUR' => 'euro',
            'USD' => 'US dollar',
            'GBP' => 'British pound',
            'CAD' => 'Canadian dollar',
            'AUD' => 'Australian dollar',
            'CHF' => 'Swiss franc',
        };
        $price = "$amount $unit" . ($amount === '1' ? '' : 's');
        return [
            new ScriptBeat(narration: "Meet the {$product->title}.", caption: $product->frames[0]->label),
            new ScriptBeat(narration: implode('. ', array_slice($product->specs, 0, 3)) . '.', caption: $product->specs[3]),
            new ScriptBeat(narration: "See the offer at $price.", caption: 'See the offer'),
        ];
    }
}
