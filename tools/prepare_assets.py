"""Build the HUD layers in assets/ from the supplied source PNGs in assets/pngs/ (left untouched).

    .venv\\Scripts\\python.exe tools\\prepare_assets.py [--preview DIR]

Writes health_frame.png, health_frame_fg.png (frame ornaments that overlap the trough, drawn over
the fill), health_empty.png, health_fill.png and health_damage.png, then prints the layout
constants that huddidor/layout.py must use. --preview DIR also writes composites at
100/70/45/15/0 % health, 384 and 768 px wide (single RGBA images plus a contact sheet per width).
"""
import argparse
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

SRC_DIR = os.path.join(ROOT, 'assets', 'pngs')
OUT_DIR = os.path.join(ROOT, 'assets')

# Source crop boxes (alpha bounds). The glow is trimmed to its core so the noisy red fringe is
# dropped, and to its bright, veined left part: further right it fades to a pale, flat orange.
CROP = {'health_frame':  ('bar.png',    (28, 12, 2151, 707)),
        'health_empty':  ('empty.png',  (113, 252, 2058, 468)),
        'health_fill':   ('health.png', (54, 289, 2118, 435)),
        'health_damage': ('glow.png',   (100, 297, 1000, 437))}

# Frame ornaments that overlap the trough, in cropped-frame pixels: skull jaw + banners, candle
# drips, bottom crest + its bones, bottom corner bones, side banners + top corner bones.
FG_REGIONS = [(830, 280, 1290, 480),
              (540, 300, 760, 390), (1360, 300, 1580, 390),
              (815, 495, 1305, 695),
              (110, 530, 345, 665), (1765, 530, 1915, 665),
              (55, 280, 200, 650), (1880, 280, 2065, 650)]
FG_MIN_LUMA = 60       # inside a region keep only bright/red ornament pixels, not the dark trough
FG_OPEN = 5            # morphological opening size: drops thin crack lines thinner than this
FG_CLOSE = 7           # closing size: fills dark shading holes inside ornaments
FG_FEATHER = 1.0       # blur radius of the mask edge

# Trough placement inside the cropped frame (frame px) and the fill/trail cavity inside the
# cropped trough (trough px). The trough keeps its own aspect: 1776 / 197 ~ 1945 / 216.
TROUGH_BOX = (172, 349, 1948, 546)
CAVITY = (38, 22, 1907, 186)

# The fill is scaled uniformly to the cavity height (texture scale preserved) and cropped to the
# cavity width, keeping its bright right end. The glow segment is scaled the same way and tiled
# with mirrored copies to cover the width. Both are then masked to the cavity's capsule shape.
FIT_ANCHOR = {'health_fill': 'right', 'health_damage': 'mirror'}
TRAIL_MAX_GAIN = 2.0   # flatten the glow's per-column alpha (soft spots), gain capped
OPAQUE_FROM = 240      # alpha at or above this becomes 255 (sources are ~252, nearly opaque)

PREVIEW_FRACTIONS = (1.0, 0.7, 0.45, 0.15, 0.0)
PREVIEW_WIDTHS = (384, 768)
PREVIEW_TRAIL = 0.15   # trail shown this far beyond the fill in previews
PREVIEW_MAX_HP = 900


def load(name):
    filename, box = CROP[name]
    with Image.open(os.path.join(SRC_DIR, filename)) as source:
        return source.convert('RGBA').crop(box)


def solidify(image):
    """Make nearly opaque pixels fully opaque, so nothing behind a layer leaks through it."""
    image = image.copy()
    image.putalpha(image.getchannel('A').point(lambda v: 255 if v >= OPAQUE_FROM else v))
    return image


def capsule_mask(size, supersample=4):
    """Anti-aliased capsule (rounded ends of radius h/2) filling `size`."""
    w, h = size
    big = Image.new('L', (w * supersample, h * supersample), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * supersample - 1, h * supersample - 1),
                                          radius=h * supersample // 2, fill=255)
    return big.resize(size, Image.LANCZOS)


def fit_texture(image, size, anchor):
    """Scale uniformly to size's height, then crop to its width (anchored left or right).

    anchor 'mirror' tiles the scaled image with alternately mirrored copies, then crops left.
    """
    w, h = size
    scaled = image.resize((round(image.width * h / image.height), h), Image.LANCZOS)
    if anchor == 'mirror':
        tiles = [scaled, scaled.transpose(Image.FLIP_LEFT_RIGHT)]
        strip = Image.new('RGBA', (w + scaled.width, h), (0, 0, 0, 0))
        for i, x in enumerate(range(0, w, scaled.width)):
            strip.paste(tiles[i % 2], (x, 0))
        return strip.crop((0, 0, w, h))
    if scaled.width < w:
        scaled = scaled.resize((w, h), Image.LANCZOS)
    scaled_w = scaled.width
    left = scaled_w - w if anchor == 'right' else 0
    return scaled.crop((left, 0, left + w, h))


def flatten_alpha(image, max_gain):
    """Scale each column's alpha so its peak reaches 255 (gain capped), keeping colour."""
    alpha = image.getchannel('A')
    w, h = alpha.size
    data = list(alpha.tobytes())
    peaks = [max(data[x::w]) for x in range(w)]
    gains = [min(max_gain, 255 / p) if p else 1.0 for p in peaks]
    out = [min(255, int(data[i] * gains[i % w])) for i in range(len(data))]
    flat = Image.new('L', (w, h))
    flat.putdata(out)
    image = image.copy()
    image.putalpha(flat)
    return image


def cavity_texture(name, size):
    texture = fit_texture(load(name), size, FIT_ANCHOR[name])
    if name == 'health_damage':
        texture = flatten_alpha(texture, TRAIL_MAX_GAIN)
    else:
        texture = solidify(texture)
    texture.putalpha(ImageChops.multiply(texture.getchannel('A'), capsule_mask(size)))
    return texture


def foreground(frame):
    """Frame ornament pixels inside FG_REGIONS, alpha preserved; transparent elsewhere."""
    r, g, b, a = frame.split()
    luma = ImageChops.lighter(ImageChops.lighter(r, g), b)
    mask = luma.point(lambda v: 255 if v >= FG_MIN_LUMA else 0)
    mask = mask.filter(ImageFilter.MinFilter(FG_OPEN)).filter(ImageFilter.MaxFilter(FG_OPEN))
    mask = mask.filter(ImageFilter.MaxFilter(FG_CLOSE)).filter(ImageFilter.MinFilter(FG_CLOSE))
    regions = Image.new('L', frame.size, 0)
    draw = ImageDraw.Draw(regions)
    for box in FG_REGIONS:
        draw.rectangle(box, fill=255)
    mask = ImageChops.multiply(mask, regions).filter(ImageFilter.GaussianBlur(FG_FEATHER))
    alpha = ImageChops.multiply(a, mask)
    fg = Image.new('RGBA', frame.size, (0, 0, 0, 0))   # clear RGB under alpha 0: a smaller PNG
    fg.paste(frame, mask=alpha.point(lambda v: 255 if v else 0))
    fg.putalpha(alpha)
    return fg


def build():
    frame = solidify(load('health_frame'))
    trough = solidify(load('health_empty'))
    cavity = (CAVITY[2] - CAVITY[0], CAVITY[3] - CAVITY[1])
    return {'health_frame': frame,
            'health_frame_fg': foreground(frame),
            'health_empty': trough,
            'health_fill': cavity_texture('health_fill', cavity),
            'health_damage': cavity_texture('health_damage', cavity)}


def layout_constants(layers):
    fw, fh = layers['health_frame'].size
    tw, th = layers['health_empty'].size
    x0, y0, x1, y1 = TROUGH_BOX
    c0, d0, c1, d1 = CAVITY
    return ('FRAME_ASPECT = %d / %d' % (fh, fw),
            'BAR_BOUNDS = (%d / %d, %d / %d, %d / %d, %d / %d)' % (x0, fw, y0, fh, x1, fw, y1, fh),
            'FILL_INSET = (%d / %d, %d / %d, %d / %d, %d / %d)' % (c0, tw, d0, th, c1, tw, d1, th))


def write_previews(directory):
    from huddidor.compose import HudLayers, compose_hud
    from huddidor.health import format_health, health_state
    from huddidor.layout import FRAME_ASPECT
    os.makedirs(directory, exist_ok=True)
    layers = HudLayers(asset_dir=OUT_DIR)
    if not layers.ok:
        raise SystemExit(layers.error)
    for width in PREVIEW_WIDTHS:
        height = round(width * FRAME_ASPECT)
        sized = layers.sized(width, height)
        pad = width // 16
        sheet = Image.new('RGBA', (width + 2 * pad, (height + pad) * len(PREVIEW_FRACTIONS) + pad),
                          (46, 50, 58, 255))
        for i, fraction in enumerate(PREVIEW_FRACTIONS):
            hp = round(PREVIEW_MAX_HP * fraction)
            text = format_health(hp, PREVIEW_MAX_HP)
            trail = min(1.0, fraction + PREVIEW_TRAIL)
            image = compose_hud(sized, fraction, trail, text, health_state(fraction), True)
            image.save(os.path.join(directory, 'hud_%d_%03d.png' % (width, round(fraction * 100))))
            sheet.alpha_composite(image, (pad, pad + i * (height + pad)))
        sheet.convert('RGB').save(os.path.join(directory, 'sheet_%d.png' % width))
    write_warning_previews(directory)


def write_warning_previews(directory, clients=((1280, 720), (1920, 1080), (3440, 1440))):
    """Top strip of a game client at default settings: HUD frame plus MOVE! at their real positions."""
    from huddidor import compose, layout
    from huddidor.health import format_health
    os.makedirs(directory, exist_ok=True)
    layers = compose.HudLayers()
    for cw, ch in clients:
        client = (0, 0, cw, ch)
        fx, fy, fw, fh = layout.frame_rect(client, 0.8, *layout.preset_xy("bottom-center", client, 0.8))
        hud = compose_hud_at(layers, fw, fh, format_health(270, 900))
        w, h, margin_y, warning = compose.render_warning(ch, compose.FONT_PATH, compose.GLOW_PATH)
        wx, wy = layout.warning_position((fx, fy, fw, fh), w, h, client, margin_y)
        strip = Image.new('RGBA', (cw, fy + fh + fh // 2), (46, 50, 58, 255))
        strip.alpha_composite(hud, (fx, fy))
        canvas = Image.new('RGBA', strip.size, (0, 0, 0, 0))
        canvas.paste(warning, (wx, wy))      # may start above the client top: the glow is cut off
        strip.alpha_composite(canvas)
        strip.convert('RGB').save(os.path.join(directory, 'warning_%dx%d.png' % (cw, ch)))


def compose_hud_at(layers, width, height, text):
    from huddidor.compose import compose_hud
    from huddidor.health import health_state
    return compose_hud(layers.sized(width, height), 0.3, 0.45, text, health_state(0.3), True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--preview', metavar='DIR', help='also write preview composites to DIR')
    args = parser.parse_args()
    layers = build()
    for name, image in layers.items():
        path = os.path.join(OUT_DIR, name + '.png')
        image.save(path, optimize=True)
        print('%-20s %4dx%-4d %7.1f KB' % (name + '.png', image.width, image.height,
                                            os.path.getsize(path) / 1024))
    print('\nhuddidor/layout.py must use:')
    for line in layout_constants(layers):
        print('    ' + line)
    if args.preview:
        write_previews(args.preview)
        print('\npreviews written to %s' % args.preview)


if __name__ == '__main__':
    main()
