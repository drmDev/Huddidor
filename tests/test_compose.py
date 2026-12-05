import os
import shutil
import tempfile
import unittest

from PIL import Image

from huddidor.compose import (ASSET_DIR, FONT_PATH, GLOW_PATH, HudLayers, compose_hud,
                              render_warning, to_bgra_premultiplied)
from huddidor.health import CRITICAL, DANGER, NORMAL
from huddidor.layout import FRAME_ASPECT

W = 384
H = round(W * FRAME_ASPECT)


class ComposeHudTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layers = HudLayers()

    def setUp(self):
        self.assertTrue(self.layers.ok, self.layers.error)
        self.sized = self.layers.sized(W, H)

    def _probe(self, fx):
        x0, y0, x1, y1 = self.sized.inner
        return x0 + int((x1 - x0) * fx), (y0 + y1) // 2

    def test_output_matches_frame_size_and_keeps_transparency(self):
        img = compose_hud(self.sized, 1.0, 1.0, '', NORMAL, False)
        self.assertEqual(img.mode, 'RGBA')
        self.assertEqual(img.size, (W, H))
        for corner in ((0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1)):
            self.assertEqual(img.getpixel(corner)[3], 0, corner)

    def test_inner_rect_lies_inside_frame(self):
        x0, y0, x1, y1 = self.sized.inner
        self.assertTrue(0 < x0 < x1 < W and 0 < y0 < y1 < H, self.sized.inner)

    def test_fill_is_clipped_not_stretched(self):
        full = compose_hud(self.sized, 1.0, 1.0, '', NORMAL, False)
        half = compose_hud(self.sized, 0.5, 0.5, '', NORMAL, False)
        probe = self._probe(0.25)
        self.assertEqual(full.getpixel(probe), half.getpixel(probe))

    def test_fill_cut_hides_fill_right_of_fraction(self):
        full = compose_hud(self.sized, 1.0, 1.0, '', NORMAL, False)
        half = compose_hud(self.sized, 0.5, 0.5, '', NORMAL, False)
        probe = self._probe(0.75)
        self.assertNotEqual(full.getpixel(probe), half.getpixel(probe))

    def test_zero_health_shows_empty_trough(self):
        zero = compose_hud(self.sized, 0.0, 0.0, '', CRITICAL, False)
        empty = compose_hud(self.sized, 0.0, 0.0, '', NORMAL, False)
        x0, y0, x1, y1 = self.sized.inner
        box = (x0 + 5, y0 + 5, x1 - 5, y1 - 5)
        self.assertEqual(zero.crop(box).tobytes(), empty.crop(box).tobytes())

    def test_trail_visible_between_fill_and_trail(self):
        a = compose_hud(self.sized, 0.5, 0.5, '', NORMAL, False)
        b = compose_hud(self.sized, 0.5, 0.9, '', NORMAL, False)
        p = self._probe(0.7)
        self.assertNotEqual(a.getpixel(p), b.getpixel(p))

    def test_nothing_drawn_outside_frame_alpha(self):
        frame_alpha = self.sized.frame.getchannel('A')
        for state in (NORMAL, DANGER, CRITICAL):
            img = compose_hud(self.sized, 1.0, 1.0, '100 / 100 (100%)', state, True)
            outside = Image.new('L', img.size, 0)
            outside.paste(255, mask=frame_alpha.point(lambda v: 255 if v == 0 else 0))
            alpha_outside = Image.composite(img.getchannel('A'), Image.new('L', img.size, 0), outside)
            self.assertEqual(alpha_outside.getbbox(), None, state)

    def test_states_differ_only_by_halo(self):
        imgs = {s: compose_hud(self.sized, 0.6, 0.6, '', s, False) for s in (NORMAL, DANGER, CRITICAL)}
        self.assertNotEqual(imgs[NORMAL].tobytes(), imgs[DANGER].tobytes())
        self.assertNotEqual(imgs[DANGER].tobytes(), imgs[CRITICAL].tobytes())
        x0, y0, x1, y1 = self.sized.inner
        box = (x0 + 5, y0 + 5, x1 - 5, y1 - 5)
        self.assertEqual(imgs[NORMAL].crop(box).tobytes(), imgs[CRITICAL].crop(box).tobytes())
        self.assertEqual(imgs[NORMAL].crop(box).tobytes(), imgs[DANGER].crop(box).tobytes())

    def test_markers_and_text_change_the_image(self):
        plain = compose_hud(self.sized, 0.8, 0.8, '', NORMAL, False)
        marked = compose_hud(self.sized, 0.8, 0.8, '', NORMAL, True)
        texted = compose_hud(self.sized, 0.8, 0.8, '720 / 900 (80%)', NORMAL, False)
        self.assertNotEqual(plain.tobytes(), marked.tobytes())
        self.assertNotEqual(plain.tobytes(), texted.tobytes())

    def test_markers_stay_visible_with_text(self):
        text = '900 / 900 (100%)'
        for width in (384, 768):
            sized = self.layers.sized(width, round(width * FRAME_ASPECT))
            on = compose_hud(sized, 1.0, 1.0, text, NORMAL, True)
            off = compose_hud(sized, 1.0, 1.0, text, NORMAL, False)
            x0, y0, x1, y1 = sized.inner
            iw = x1 - x0
            for at in (0.5, 0.2):
                x = x0 + round(iw * at)
                for y in (y0 + 2, y1 - 3):
                    self.assertNotEqual(on.getpixel((x, y)), off.getpixel((x, y)), (width, at, y))

    def test_compose_does_not_mutate_cached_layers(self):
        before = self.sized.frame.tobytes()
        compose_hud(self.sized, 0.3, 0.6, '270 / 900 (30%)', DANGER, True)
        self.assertEqual(self.sized.frame.tobytes(), before)

    def test_out_of_range_fractions_are_clamped(self):
        over = compose_hud(self.sized, 1.5, 2.0, '', NORMAL, False)
        full = compose_hud(self.sized, 1.0, 1.0, '', NORMAL, False)
        self.assertEqual(over.tobytes(), full.tobytes())
        under = compose_hud(self.sized, -1.0, -1.0, '', NORMAL, False)
        zero = compose_hud(self.sized, 0.0, 0.0, '', NORMAL, False)
        self.assertEqual(under.tobytes(), zero.tobytes())


class HudLayersTests(unittest.TestCase):
    def test_resized_layers_are_cached(self):
        layers = HudLayers()
        self.assertIs(layers.sized(384, 125), layers.sized(384, 125))

    def test_cache_keeps_last_four_sizes(self):
        layers = HudLayers()
        first = layers.sized(200, 65)
        for w in (210, 220, 230, 240):
            layers.sized(w, round(w * FRAME_ASPECT))
        self.assertIsNot(layers.sized(200, 65), first)

    def test_fill_and_trail_are_full_inner_width(self):
        sized = HudLayers().sized(768, round(768 * FRAME_ASPECT))
        x0, y0, x1, y1 = sized.inner
        self.assertEqual(sized.fill.size, (x1 - x0, y1 - y0))
        self.assertEqual(sized.trail.size, (x1 - x0, y1 - y0))

    def test_missing_assets_reports_not_ok(self):
        layers = HudLayers(asset_dir=tempfile.mkdtemp())
        self.assertFalse(layers.ok)
        self.assertTrue(layers.error)

    def test_one_missing_layer_reports_not_ok(self):
        tmp = tempfile.mkdtemp()
        try:
            for name in ('health_frame.png', 'health_frame_fg.png', 'health_empty.png', 'health_fill.png'):
                shutil.copy(os.path.join(ASSET_DIR, name), tmp)
            self.assertFalse(HudLayers(asset_dir=tmp).ok)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class WarningTests(unittest.TestCase):
    def test_render_warning_has_soft_alpha(self):
        w, h, margin, img = render_warning(1080, FONT_PATH, GLOW_PATH)
        self.assertEqual(img.size, (w, h))
        self.assertTrue(0 < margin < h)
        alphas = set(img.getchannel('A').tobytes())
        self.assertTrue(len(alphas) > 10 and 0 in alphas and 255 in alphas)

    def test_render_warning_scales_with_client_height(self):
        small = render_warning(720, FONT_PATH, GLOW_PATH)
        big = render_warning(2160, FONT_PATH, GLOW_PATH)
        self.assertGreater(big[1], small[1])

    def test_render_warning_without_glow_still_draws_text(self):
        w, h, margin, img = render_warning(1080, FONT_PATH, os.path.join(tempfile.mkdtemp(), 'none.png'))
        self.assertIn(255, set(img.getchannel('A').tobytes()))

    def test_bgra_premultiplied(self):
        img = Image.new('RGBA', (1, 1), (200, 100, 50, 128))
        b, g, r, a = to_bgra_premultiplied(img)
        self.assertEqual(a, 128)
        self.assertAlmostEqual(r, 100, delta=1)
        self.assertAlmostEqual(g, 50, delta=1)
        self.assertAlmostEqual(b, 25, delta=1)


if __name__ == '__main__':
    unittest.main()
