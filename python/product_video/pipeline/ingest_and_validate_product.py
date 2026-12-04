"""Pure validation of affiliate product JSON: no network, no disk and no credentials."""
from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NoReturn
from urllib.parse import urlsplit

from generated import types as t

_CURRENCIES = ('EUR', 'USD', 'GBP', 'CAD', 'AUD', 'CHF')
_AMOUNT = re.compile(r'\A(0|[1-9][0-9]{0,6})(?:\.([0-9]{1,2}))?\Z')
_CONTROL = re.compile(r'[\x00-\x1F\x7F]')
_PRINTABLE_ASCII = re.compile(r'\A[\x21-\x7E]+\Z')
_PHP_TRIM = ' \t\n\r\0\x0b'


class IngestAndValidateProductStep:
    def __call__(self, request: t.VideoRequest) -> t.ProductDetails:
        try:
            data = json.loads(request.productJson, parse_float=Decimal)
        except ValueError:
            _reject('Provide a valid product JSON object.')
        if not isinstance(data, dict):
            _reject('Provide a product JSON object.')
        title = _label(data.get('title'), 'title', 72)
        brand = _label(data.get('brand'), 'brand', 38)
        currency = _label(data.get('currency'), 'currency', 3).upper()
        if currency not in _CURRENCIES:
            _reject('currency must be EUR, USD, GBP, CAD, AUD or CHF.')
        price = _cents(data.get('price'))
        original = _cents(data['originalPrice'] if data.get('originalPrice') is not None else data.get('price'))
        percent = ((original - price) * 100 + original // 2) // original if original > price else 0
        rating = data.get('rating')
        if isinstance(rating, bool) or not isinstance(rating, (int, Decimal)) or rating < 0 or rating > 5:
            _reject('rating must be a number from 0 to 5.')
        specs = data.get('specs')
        if not isinstance(specs, list) or len(specs) != 4:
            _reject('Provide four specs.')
        specs = [_label(spec, 'spec', 40) for spec in specs]
        frames = data['frames'] if 'frames' in data and data['frames'] is not None else [{'label': title}] * 3
        if not isinstance(frames, list) or len(frames) != 3:
            _reject('Provide three frames or omit frames to generate slides.')
        return t.ProductDetails(
            jobId=request.jobId, title=title, brand=brand,
            price=f'{currency} {price // 100}.{price % 100:02d}',
            badge=f'SAVE {percent}%' if percent > 0 else '',
            rating=str(Decimal(rating).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)),
            specs=tuple(specs), frames=tuple(_frame(frame) for frame in frames),
            affiliateUrl=_url(data.get('affiliateUrl')),
        )


def _frame(frame: Any) -> t.Frame:
    if not isinstance(frame, dict):
        _reject('Each frame must be an object with a label and optional imageUrl.')
    image = frame.get('imageUrl')
    return t.Frame(label=_label(frame.get('label'), 'frame label', 45),
                   imageUrl=_url(image) if image is not None else '')


def _cents(amount: Any) -> int:
    if isinstance(amount, bool) or not isinstance(amount, (int, Decimal, str)):
        _reject('Prices must be nonnegative amounts with at most two decimal places.')
    parts = _AMOUNT.match(str(amount))
    if not parts:
        _reject('Prices must be nonnegative amounts with at most two decimal places.')
    return int(parts.group(1)) * 100 + int((parts.group(2) or '').ljust(2, '0'))


def _label(value: Any, field: str, limit: int) -> str:
    if (not isinstance(value, str) or value.strip(_PHP_TRIM) == ''
            or len(value.strip(_PHP_TRIM).encode('utf-8')) > limit or _CONTROL.search(value)):
        _reject(f'{field} must be a single line of up to {limit} bytes.')
    return value.strip(_PHP_TRIM)


def _url(value: Any) -> str:
    message = 'Product and image URLs must use HTTPS and omit credentials.'
    if not isinstance(value, str) or len(value) > 2048 or not _PRINTABLE_ASCII.match(value):
        _reject(message)
    try:
        parts = urlsplit(value)
    except ValueError:
        _reject(message)
    if parts.scheme != 'https' or not parts.hostname or parts.username is not None or parts.password is not None:
        _reject(message)
    return value


def _reject(message: str) -> NoReturn:
    raise t.TpfBusinessRejectionError('INVALID_PRODUCT', message)
