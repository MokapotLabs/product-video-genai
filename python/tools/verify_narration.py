#!/usr/bin/env python3
"""Fast checks for narration timing, script validation and a non-coffee fixture (no TPF needed)."""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from generated import types as t  # noqa: E402
from product_video.adapter.mock_script import MockScriptAdapter  # noqa: E402
from product_video.adapter.script_format import decode  # noqa: E402
from product_video.pipeline.ingest_and_validate_product import IngestAndValidateProductStep  # noqa: E402
from product_video.pipeline.validate_short_script import ValidateShortScriptStep  # noqa: E402
from product_video.video import narration_audio  # noqa: E402


def check(valid: bool, message: str) -> None:
    if not valid:
        raise RuntimeError(message)


def silence(ms: int) -> bytes:
    return bytes((ms * narration_audio.SAMPLE_RATE // 1000) * 2)


tone = struct.pack('<h', 1500)
speech = tone * 26460 + silence(180) + tone * 17640
soft_ending = struct.pack('<h', 120) * 1764
raw = silence(600) + speech + soft_ending + silence(3300)
beat = narration_audio.edit_beat(raw, False)
last = narration_audio.edit_beat(raw, True)

check(beat.startswith(silence(40) + speech + soft_ending), 'Trim changed speech, an internal pause, or a quiet word ending.')
check(len(beat) == len(silence(1400)), 'Inter-beat silence was not shortened.')
check(len(last) == len(silence(1600)), 'Closing beat lost its end hold.')
wave = narration_audio.wave(beat + last)
check(wave[:4] == b'RIFF' and wave[44:] == beat + last, 'WAV payload differs from the edited beats.')
check(struct.unpack('<I', wave[40:44])[0] == len(beat + last), 'WAV data size is incorrect.')

fixture = {
    'title': 'Rechargeable Desk Lamp', 'brand': 'Beacon', 'currency': 'GBP',
    'price': '39.00', 'originalPrice': '49.00', 'rating': 4.5,
    'specs': ['Three dimming levels', 'USB-C charging', 'Adjustable arm', 'Amber light mode'],
    'affiliateUrl': 'https://example.com/products/beacon-desk-lamp',
}
details = IngestAndValidateProductStep()(t.VideoRequest(jobId='a' * 32, productJson=json.dumps(fixture)))
check(details.price == 'GBP 39.00' and details.badge == 'SAVE 20%' and details.rating == '4.5', 'Unexpected price, badge or rating.')
beats = MockScriptAdapter().generate(details)
check(beats[0].narration == 'Meet the Rechargeable Desk Lamp.', 'The opening must use the supplied product title.')
check('USB-C charging' in beats[1].narration, 'The product features must come from the fixture.')
check(beats[2].narration == 'See the offer at 39 British pounds.', 'The closing line must use the fixture price and currency.')
encoded = {'beats': [{'narration': b.narration, 'caption': b.caption} for b in beats]}
check(len(decode(json.dumps(encoded))) == 3, 'Expected three valid beats.')
encoded['beats'][2]['narration'] = 'See the offer at'
try:
    decode(json.dumps(encoded))
    raise SystemExit('An unfinished closing line was accepted.')
except RuntimeError as error:
    check(str(error) == 'Invalid script beat text.', 'Unexpected error for an unfinished beat.')

prepared = t.PreparedProduct(product=details, slides=('slide-1.png', 'slide-2.png', 'slide-3.png'))
validated = ValidateShortScriptStep()(t.ScriptedProduct(prepared=prepared, beats=tuple(beats)))
check(validated.beats[0].narration == beats[0].narration, 'Valid beats must pass ValidateShortScriptStep unchanged.')
broken = (t.ScriptBeat(narration='Unfinished', caption='Bad'), beats[1], beats[2])
recovered = ValidateShortScriptStep()(t.ScriptedProduct(prepared=prepared, beats=broken))
check(recovered.beats[0].narration == beats[0].narration,
      'ValidateShortScriptStep must fall back deterministically when model output drifts.')
print('PASS narration timing, script validation and non-coffee fixture')
