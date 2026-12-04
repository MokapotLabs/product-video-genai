from __future__ import annotations

from PIL import Image, UnidentifiedImageError

from generated import types as t

from ..settings import SHARED_ROOT
from ..support.job import Job
from ..support.telemetry import StageTelemetry
from ..video.slide_artwork import SlideArtwork

_STUDIOS = {
    ('Meridian Coffee', 'Burr Coffee Grinder'): 'meridian',
    ('Breakline', 'Drift 138 Kiteboard'): 'breakline',
    ('Vela Padel', 'Arc Carbon Padel Racket'): 'vela',
}


def _open(path) -> Image.Image | None:
    try:
        with Image.open(path) as image:
            image.load()
            return image.copy()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, ValueError):
        return None


class PrepareArtworkCommand:
    def __call__(self, fetched: t.FetchedProduct, event: StageTelemetry) -> t.PreparedProduct:
        product = fetched.product
        job = Job(product.jobId)
        artwork = SlideArtwork()
        studio = _STUDIOS.get((product.brand, product.title))
        slides, sources = [], []
        for index, source in enumerate(fetched.images):
            photo = None
            if source == f'source-{index}.image':
                photo = _open(job.path(source))
                if photo is None:
                    event.warning = 'A fetched image could not be decoded. Using fallback artwork.'
            sample = photo is None and studio is not None
            if sample:
                photo = _open(SHARED_ROOT / 'fixtures' / studio / f'shot-{index + 1}.jpg')
            sources.append('type' if photo is None else ('studio' if sample else 'product'))
            slides.append(artwork.write(product, index, photo, sample, job))
        event.adapter = 'pillow-' + sources[0] if len(set(sources)) == 1 else 'pillow-mixed-artwork'
        return t.PreparedProduct(product=product, slides=tuple(slides))
