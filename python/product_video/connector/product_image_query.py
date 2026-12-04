from __future__ import annotations

import http.client
import io
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit

from PIL import Image

from generated import types as t

from ..settings import setting
from ..support.job import Job
from ..support.telemetry import StageTelemetry

_HOST = re.compile(r'\A[a-z0-9][a-z0-9.-]+\Z')
_MAX_BYTES = 5_000_000


class ProductImageQuery:
    """Fetch optional product photos from allow-listed HTTPS hosts; never fail the job over a photo."""

    def __call__(self, product: t.ProductDetails, event: StageTelemetry) -> t.FetchedProduct:
        job = Job(product.jobId)
        job.initialize()
        images = []
        event.adapter = 'bundled-or-supplied'
        for index, frame in enumerate(product.frames):
            name = ''
            if frame.imageUrl != '':
                event.adapter = 'https'
                data = _fetch(frame.imageUrl)
                if data is None:
                    event.warning = 'One or more product images could not be fetched. Using fallback artwork.'
                else:
                    name = f'source-{index}.image'
                    job.write(name, data)
            images.append(name)
        return t.FetchedProduct(product=product, images=tuple(images))


class _PinnedHttps(http.client.HTTPSConnection):
    """Connect to a pre-validated address while still verifying the certificate for the real host name."""

    def __init__(self, host: str, address: str, timeout: float) -> None:
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, 443), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _fetch(url: str) -> bytes | None:
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    allowed = [entry.strip() for entry in setting('IMAGE_HOST_ALLOWLIST').lower().split(',')]
    try:
        port = parts.port
    except ValueError:
        return None
    if host == '' or host not in allowed or not _HOST.match(host) or port not in (443, None):
        return None
    try:
        addresses = dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM))
    except OSError:
        return None
    target = (parts.path or '/') + (f'?{parts.query}' if parts.query else '')
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            continue
        connection = _PinnedHttps(host, address, 4)
        try:
            connection.request('GET', target, headers={'Accept': 'image/jpeg, image/png, image/webp'})
            reply = connection.getresponse()
            if reply.status < 200 or reply.status >= 300:
                return None
            data = reply.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                return None
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in ('JPEG', 'PNG', 'WEBP') or image.width * image.height > 12_000_000:
                    return None
            return data
        except (OSError, http.client.HTTPException, Image.DecompressionBombError, SyntaxError, ValueError):
            return None
        finally:
            connection.close()
    return None
