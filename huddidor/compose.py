"""Pillow composition of the health HUD and the MOVE! warning image.

HudLayers loads the prepared PNG layers once. sized(w, h) resizes them for one frame size and
caches the result; compose_hud then only crops the full-width fill and trail textures (never
resizes them per health fraction) and stacks the layers into a frame-sized RGBA image.
"""
import os
from collections import OrderedDict

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from huddidor.health import CRITICAL, DANGER
from huddidor.layout import BAR_BOUNDS, FILL_INSET, sub_rect

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets')
FONT_PATH = os.path.join(ASSET_DIR, 'fonts', 'MetalMania-Regular.ttf')
GLOW_PATH = os.path.join(ASSET_DIR, 'alert_glow.png')

LAYER_FILES = {
    'frame': 'health_frame.png',
    'frame_fg': 'health_frame_fg.png',
    'trough': 'health_empty.png',
    'fill': 'health_fill.png',
    'trail': 'health_damage.png',
}
CACHE_SIZE = 4
BASE_WIDTH = 384                 # frame width at which marker sizes are given in pixels

DANGER_GLOW = ('#FFB040', 0.55)
CRITICAL_GLOW = ('#FF2A1A', 0.85)
HALO_BLUR = 0.12                 # Gaussian blur radius, as a fraction of the inner height

MARKERS = (0.5, 0.2)
MARKER_WIDTH = 2
MARKER_COLOR = (20, 8, 4, 200)
MARKER_HIGHLIGHT = (232, 220, 200, 140)
MARKER_STUB = 0.15               # notch tick length at the inner top and bottom edges, as a
                                 # fraction of the inner height: clear of the centred text
MARKER_RIM = 2                   # px (at BASE_WIDTH) each tick reaches into the trough rim

TEXT_SIZE = 1.0
TEXT_FILL = (245, 236, 220, 255)
TEXT_STROKE = (15, 5, 3, 255)

WARNING_TEXT = 'MOVE!'
WARNING_SIZE = 0.065             # text size, as a fraction of the game window height
PRIMARY_COLOR = (255, 64, 40, 255)
OUTLINE_COLOR = (20, 4, 4, 255)
WARNING_GLOW = ('#D01414', 0.75)


def _rgb(color):
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _tinted(alpha, color):
    """A solid `color` ('#rrggbb') image using `alpha` (mode L) as its alpha channel."""
    image = Image.new('RGBA', alpha.size, _rgb(color) + (0,))
    image.putalpha(alpha)
    return image


def _load_font(font_path, size):
    try:
        return ImageFont.truetype(font_path, size)
    except OSError:
        return ImageFont.load_default(size)


class SizedLayers:
    """Layers resized for one frame size. All rects are frame-local pixels.

    trough_box is the trough rect; inner = (x0, y0, x1, y1) is the fill/trail rect.
    """

    def __init__(self, size, frame, frame_fg, trough, trough_box, fill, trail, inner, halos,
                 marker, font, stroke):
        self.size = size
        self.frame = frame
        self.frame_fg = frame_fg
        self.trough = trough
        self.trough_box = trough_box
        self.fill = fill
        self.trail = trail
        self.inner = inner
        self.halos = halos
        self.marker = marker
        self.font = font
        self.stroke = stroke


class HudLayers:
    """The five prepared PNG layers, loaded once as RGBA; .ok is False (with .error) if any failed."""

    def __init__(self, asset_dir=ASSET_DIR, font_path=FONT_PATH):
        self.font_path = font_path
        self.ok = False
        self.error = None
        self._images = {}
        self._cache = OrderedDict()
        try:
            for key, name in LAYER_FILES.items():
                with Image.open(os.path.join(asset_dir, name)) as source:
                    self._images[key] = source.convert('RGBA')
            self.ok = True
        except (OSError, ValueError) as error:
            self.error = 'HUD assets unavailable: %s' % error
            self._images = {}

    def sized(self, w, h):
        """Layers resized for a w x h frame; cached per size (the last CACHE_SIZE sizes)."""
        if not self.ok:
            raise RuntimeError(self.error or 'HUD assets unavailable')
        key = (int(w), int(h))
        layers = self._cache.get(key)
        if layers is not None:
            self._cache.move_to_end(key)
            return layers
        layers = self._build(*key)
        self._cache[key] = layers
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return layers

    def _build(self, w, h):
        src = self._images
        frame = src['frame'].resize((w, h), Image.LANCZOS)
        frame_fg = src['frame_fg'].resize((w, h), Image.LANCZOS)
        # LANCZOS ringing can leave faint fg alpha where the resized frame is clear: clip it.
        frame_fg.putalpha(ImageChops.darker(frame_fg.getchannel('A'), frame.getchannel('A')))

        tx0, ty0, tx1, ty1 = sub_rect(w, h, BAR_BOUNDS)
        tw, th = max(1, tx1 - tx0), max(1, ty1 - ty0)
        trough = src['trough'].resize((tw, th), Image.LANCZOS)

        ix0, iy0, ix1, iy1 = sub_rect(tw, th, FILL_INSET)
        inner = (tx0 + ix0, ty0 + iy0, tx0 + ix1, ty0 + iy1)
        iw, ih = max(1, ix1 - ix0), max(1, iy1 - iy0)
        fill = src['fill'].resize((iw, ih), Image.LANCZOS)
        trail = src['trail'].resize((iw, ih), Image.LANCZOS)

        halos = self._halos(frame, trough, (tx0, ty0), ih)
        marker = self._marker(w, ih)
        size = max(6, round(TEXT_SIZE * ih))
        font = _load_font(self.font_path, size)
        stroke = max(1, size // 9)
        return SizedLayers((w, h), frame, frame_fg, trough, (tx0, ty0, tx1, ty1), fill, trail, inner,
                           halos, marker, font, stroke)

    @staticmethod
    def _halos(frame, trough, trough_pos, inner_h):
        """Amber and red glows around the trough: outside it only, and never outside the frame."""
        shape = Image.new('L', frame.size, 0)
        shape.paste(trough.getchannel('A'), trough_pos)
        blurred = shape.filter(ImageFilter.GaussianBlur(max(1.0, HALO_BLUR * inner_h)))
        outer = ImageChops.subtract(blurred, shape)
        outer = ImageChops.multiply(outer, frame.getchannel('A'))
        halos = {}
        for state, (color, strength) in ((DANGER, DANGER_GLOW), (CRITICAL, CRITICAL_GLOW)):
            # The outer half of a blurred edge peaks near 50% alpha; double it so strength is the peak.
            alpha = outer.point(lambda v, s=strength: min(255, int(v * 2 * s)))
            halos[state] = _tinted(alpha, color)
        return halos

    @staticmethod
    def _marker(frame_w, inner_h):
        scale = frame_w / BASE_WIDTH
        dark = max(1, round(MARKER_WIDTH * scale))
        light = max(1, round(scale))
        rim = max(1, round(MARKER_RIM * scale))
        height = max(1, round(MARKER_STUB * inner_h)) + rim
        marker = Image.new('RGBA', (dark + light, height), MARKER_COLOR)
        marker.paste(Image.new('RGBA', (light, height), MARKER_HIGHLIGHT), (dark, 0))
        return marker


def _clamp(value):
    return min(1.0, max(0.0, float(value)))


def compose_hud(sized, fraction, trail, text, state, markers):
    """The HUD as a frame-sized RGBA image for one health fraction, trail position and state."""
    image = sized.frame.copy()
    halo = sized.halos.get(state)
    if halo is not None:
        image.alpha_composite(halo)
    image.alpha_composite(sized.trough, sized.trough_box[:2])

    x0, y0, x1, y1 = sized.inner
    iw, ih = x1 - x0, y1 - y0
    trail_w = round(iw * _clamp(trail))
    if trail_w > 0:
        image.alpha_composite(sized.trail, (x0, y0), (0, 0, trail_w, ih))
    fill_w = round(iw * _clamp(fraction))
    if fill_w > 0:
        image.alpha_composite(sized.fill, (x0, y0), (0, 0, fill_w, ih))

    image.alpha_composite(sized.frame_fg)

    if text:
        draw = ImageDraw.Draw(image)
        draw.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=sized.font, anchor='mm', fill=TEXT_FILL,
                  stroke_width=sized.stroke, stroke_fill=TEXT_STROKE)

    if markers:
        # Two notch ticks per threshold, on the top and bottom edges, drawn over the text (which
        # now fills the bar height) so the thresholds always stay visible.
        mw, mh = sized.marker.size
        rim = mh - max(1, round(MARKER_STUB * ih))
        for at in MARKERS:
            x = x0 + round(iw * at) - mw // 2
            image.alpha_composite(sized.marker, (x, y0 - rim))
            image.alpha_composite(sized.marker, (x, y1 - mh + rim))
    return image


def render_warning(client_h, font_path, glow_path):
    """The MOVE! warning for a game window height: (width, height, margin_y, RGBA image).

    Big outlined text over a soft red glow; margin_y is the transparent space below the text.
    """
    size = max(24, int(client_h * WARNING_SIZE))
    font = _load_font(font_path, size)
    stroke = max(2, size // 14)
    probe = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    box = probe.textbbox((0, 0), WARNING_TEXT, font=font, stroke_width=stroke)
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    margin_x = int(text_w * 0.55)
    margin_y = int(text_h * 0.75)
    width, height = text_w + margin_x * 2, text_h + margin_y * 2
    image = Image.new('RGBA', (width, height), (0, 0, 0, 0))

    if os.path.isfile(glow_path):
        color, strength = WARNING_GLOW
        try:
            with Image.open(glow_path) as source:
                glow = _tinted(source.convert('RGBA').getchannel('A'), color).resize((width, height),
                                                                                    Image.LANCZOS)
            glow.putalpha(glow.getchannel('A').point(lambda v: int(v * strength)))
            image.alpha_composite(glow)
        except (OSError, ValueError):
            pass

    draw = ImageDraw.Draw(image)
    draw.text((width // 2 - text_w // 2 - box[0], margin_y - box[1]), WARNING_TEXT, font=font,
              fill=PRIMARY_COLOR, stroke_width=stroke, stroke_fill=OUTLINE_COLOR)
    return width, height, margin_y, image


def to_bgra_premultiplied(image):
    """Premultiplied BGRA bytes of an RGBA image, as UpdateLayeredWindow expects."""
    r, g, b, a = image.convert('RGBa').split()
    return Image.merge('RGBA', (b, g, r, a)).tobytes()
