"""Vertical 1080 × 1920 slide artwork drawn with Pillow: a photo layer and a transparent graphics layer."""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from generated import types as t

from ..settings import setting
from ..support.job import Job

WIDTH = 1080
HEIGHT = 1920
BACKGROUND = (0x17, 0x1A, 0x16)
INK = (0xF5, 0xEF, 0xE1)
MUTED = (0xC6, 0xC7, 0xBA)
ACCENT = (0xE2, 0xB9, 0x77)
# Sizes below are typographic points, as in the PHP edition; 1 pt renders as 4/3 px at 96 dpi.
_PX_PER_POINT = 4 / 3

_FONT_CANDIDATES = {
    'display': ('DISPLAY_FONT_PATH', '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
                '/System/Library/Fonts/Supplemental/Georgia.ttf'),
    'bold': ('FONT_PATH', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
             '/System/Library/Fonts/Supplemental/Arial Bold.ttf'),
    'regular': ('FONT_PATH', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
                '/System/Library/Fonts/Supplemental/Arial.ttf'),
}


def font(style: str) -> str:
    variable, *paths = _FONT_CANDIDATES.get(style, _FONT_CANDIDATES['regular'])
    for candidate in (setting(variable), *paths):
        if candidate:
            try:
                with open(candidate, 'rb'):
                    return candidate
            except OSError:
                continue
    raise RuntimeError('Install DejaVu Sans and Serif or configure readable TrueType fonts.')


@lru_cache(maxsize=256)
def truetype(path: str, pixels: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, pixels)


def text_width(path: str, pixels: float, label: str) -> float:
    return truetype(path, pixels).getlength(label)


class SlideArtwork:
    def write(self, product: t.ProductDetails, index: int, photo: Image.Image | None, studio: bool, job: Job) -> str:
        shot = Image.new('RGB', (WIDTH, HEIGHT), BACKGROUND)
        graphics = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
        if photo is not None:
            self._photo(shot, photo, studio)

        display, sans, bold = font('display'), font('regular'), font('bold')
        shot_draw = ImageDraw.Draw(shot, 'RGBA')
        layer = ImageDraw.Draw(graphics)
        self._line(layer, bold, product.brand.upper(), 96, 148, 26, INK)
        layer.rectangle((96, 183, 162, 186), fill=ACCENT)
        title = (product.frames[index].label
                 if index == 1 and product.frames[index].label != product.title else product.title)
        self._headline(layer, display, title)

        if photo is None:
            self._line(shot_draw, display, product.specs[3 if index == 2 else index], 96, 969, 78, ACCENT)
        if index == 0:
            self._line(layer, bold, f'{product.rating} / 5', 96, 1460, 44, INK, 245)
            self._line(layer, sans, 'Customer rating', 96, 1510, 24, MUTED)
        elif index == 2:
            currency, amount = product.price.split(' ', 1)
            symbol = {'EUR': '€', 'USD': '$', 'GBP': '£'}.get(currency)
            self._line(layer, display, symbol + amount if symbol else product.price, 96, 1468, 92, INK, 750)
            self._line(layer, bold, product.badge, 102, 1532, 24, ACCENT)

        number = index + 1
        try:
            shot.save(job.path(f'shot-{number}.jpg'), 'JPEG', quality=94)
            graphics.save(job.path(f'graphics-{number}.png'), 'PNG', compress_level=3)
        except OSError as error:
            raise RuntimeError('Could not encode video layers.') from error
        slide = shot.convert('RGBA')
        slide.alpha_composite(graphics)
        if index == 1:
            slide_draw = ImageDraw.Draw(slide)
            for i, spec in enumerate(product.specs[:3]):
                self._line(slide_draw, bold, spec, 96, 1400 + 62 * i, 29, INK, 840)
        name = f'slide-{number}.png'
        try:
            slide.convert('RGB').save(job.path(name), 'PNG', compress_level=3)
        except OSError as error:
            raise RuntimeError('Could not encode storyboard slide.') from error
        return name

    def _photo(self, shot: Image.Image, photo: Image.Image, studio: bool) -> None:
        height, top = 1060, 364
        source = photo.convert('RGB')
        if studio:
            shot.paste(source.resize((WIDTH, height), Image.Resampling.LANCZOS), (0, top))
        else:
            scale = min(960 / source.width, height / source.height)
            w, h = max(1, round(source.width * scale)), max(1, round(source.height * scale))
            shot.paste(source.resize((w, h), Image.Resampling.LANCZOS), ((WIDTH - w) // 2, top + (height - h) // 2))
        draw = ImageDraw.Draw(shot, 'RGBA')
        # Fade the photo into the background at its top and bottom edges.
        for edge, (length, direction) in ((top, (150, 1)), (top + height - 1, (240, -1))):
            for i in range(length):
                opacity = (1 - i / length) ** 2
                transparency = round(127 * (1 - opacity))
                y = edge + i * direction
                draw.line(((0, y), (WIDTH - 1, y)), fill=(*BACKGROUND, round(255 * (1 - transparency / 127))))

    def _headline(self, draw: ImageDraw.ImageDraw, display: str, title: str) -> None:
        words = title.split(' ')
        lead = ''
        while len(words) > 1 and self._width(display, 72, (lead + ' ' + words[0]).strip()) <= 860:
            lead = (lead + ' ' + words.pop(0)).strip()
        if lead == '' or self._width(display, 72, title) <= 860:
            self._line(draw, display, title, 89, 328, 72, INK, 870)
            return
        self._line(draw, display, lead, 89, 318, 72, INK, 870)
        self._line(draw, display, ' '.join(words), 89, 422, 72, INK, 870)

    def _line(self, draw: ImageDraw.ImageDraw, path: str, label: str, x: int, y: int, size: int,
              color: tuple[int, int, int], limit: int = 860) -> None:
        if label == '':
            return
        while size > 14 and self._width(path, size, label) > limit:
            size -= 1
        draw.text((x, y), label, font=truetype(path, size * _PX_PER_POINT), fill=color, anchor='ls')

    @staticmethod
    def _width(path: str, size: int, label: str) -> float:
        return text_width(path, size * _PX_PER_POINT, label)
