<?php
declare(strict_types=1);

define('SKIP_DOTENV', true);
require dirname(__DIR__) . '/src/bootstrap.php';
require PROJECT_ROOT . '/generated/types.php';

use ProductVideo\Adapter\{MockScriptAdapter, ScriptFormat};
use ProductVideo\Pipeline\{IngestAndValidateProductStep, ValidateShortScriptStep};
use ProductVideo\Video\NarrationAudio;
use Tpf\ProductVideo\{PreparedProduct, ScriptBeat, ScriptedProduct, VideoRequest};

function check(bool $valid, string $message): void
{
    if (!$valid) {
        throw new RuntimeException($message);
    }
}

$silence = static fn(int $ms): string => str_repeat("\0", intdiv($ms * NarrationAudio::SAMPLE_RATE, 1000) * 2);
$tone = pack('v', 1500);
$speech = str_repeat($tone, 26460) . $silence(180) . str_repeat($tone, 17640);
$softEnding = str_repeat(pack('v', 120), 1764);
$raw = $silence(600) . $speech . $softEnding . $silence(3300);
$beat = NarrationAudio::editBeat($raw, false);
$last = NarrationAudio::editBeat($raw, true);

check(str_starts_with($beat, $silence(40) . $speech . $softEnding), 'Trim changed speech, an internal pause, or a quiet word ending.');
check(strlen($beat) === strlen($silence(1400)), 'Inter-beat silence was not shortened.');
check(strlen($last) === strlen($silence(1600)), 'Closing beat lost its end hold.');
$wave = NarrationAudio::wave($beat . $last);
check(substr($wave, 0, 4) === 'RIFF' && substr($wave, 44) === $beat . $last, 'WAV payload differs from the edited beats.');
check(unpack('V', substr($wave, 40, 4))[1] === strlen($beat . $last), 'WAV data size is incorrect.');

$fixture = [
    'title' => 'Rechargeable Desk Lamp',
    'brand' => 'Beacon',
    'currency' => 'GBP',
    'price' => '39.00',
    'originalPrice' => '49.00',
    'rating' => 4.5,
    'specs' => ['Three dimming levels', 'USB-C charging', 'Adjustable arm', 'Amber light mode'],
    'affiliateUrl' => 'https://example.com/products/beacon-desk-lamp',
];
$details = (new IngestAndValidateProductStep())(new VideoRequest(
    jobId: str_repeat('a', 32), productJson: json_encode($fixture, JSON_THROW_ON_ERROR)));
$beats = (new MockScriptAdapter())->generate($details);
check($beats[0]->narration === 'Meet the Rechargeable Desk Lamp.', 'The opening must use the supplied product title.');
check(str_contains($beats[1]->narration, 'USB-C charging'), 'The product features must come from the fixture.');
check($beats[2]->narration === 'See the offer at 39 British pounds.', 'The closing line must use the fixture price and currency.');
check(count(ScriptFormat::decode(json_encode(['beats' => $beats], JSON_THROW_ON_ERROR))) === 3, 'Expected three valid beats.');
$unfinished = json_decode(json_encode(['beats' => $beats], JSON_THROW_ON_ERROR), true, flags: JSON_THROW_ON_ERROR);
$unfinished['beats'][2]['narration'] = 'See the offer at';
try {
    ScriptFormat::decode(json_encode($unfinished, JSON_THROW_ON_ERROR));
} catch (RuntimeException $error) {
    check($error->getMessage() === 'Invalid script beat text.', 'Unexpected error for an unfinished beat.');
    $prepared = new PreparedProduct(product: $details, slides: ['slide-1.png', 'slide-2.png', 'slide-3.png']);
    $validated = (new ValidateShortScriptStep())(new ScriptedProduct(prepared: $prepared, beats: $beats));
    check($validated->beats[0]->narration === $beats[0]->narration, 'Valid beats must pass ValidateShortScriptStep unchanged.');
    $broken = [
        new ScriptBeat(narration: 'Unfinished', caption: 'Bad'),
        $beats[1],
        $beats[2],
    ];
    $recovered = (new ValidateShortScriptStep())(new ScriptedProduct(prepared: $prepared, beats: $broken));
    check($recovered->beats[0]->narration === $beats[0]->narration, 'ValidateShortScriptStep must fall back deterministically when model output drifts.');
    fwrite(STDOUT, "PASS narration timing, script validation and non-coffee fixture\n");
    exit(0);
}
throw new RuntimeException('An unfinished closing line was accepted.');
