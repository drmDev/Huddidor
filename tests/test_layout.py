import unittest

from huddidor import compose
from huddidor.layout import (BAR_BOUNDS, FILL_INSET, FRAME_ASPECT, EDGE_MARGIN, MIN_FRAME_W, WARNING_GAP,
                             PRESETS, frame_rect, preset_xy, sub_rect, warning_position)


class FrameRectTests(unittest.TestCase):
    def test_default_frame_1080p(self):
        left, top, w, h = frame_rect((0, 0, 1920, 1080), 1.0, 0.5, 0.12)
        self.assertEqual((w, top), (384, 130))
        self.assertEqual(left, (1920 - 384) // 2)
        self.assertEqual(h, round(w * FRAME_ASPECT))

    def test_follows_window_origin(self):
        self.assertEqual(frame_rect((100, 50, 1920, 1080), 1, .5, .12)[:2], (100 + 768, 50 + 130))

    def test_scale_preserves_aspect(self):
        _, _, w, h = frame_rect((0, 0, 1920, 1080), 1.5, .5, .12)
        self.assertAlmostEqual(h / w, FRAME_ASPECT, places=2)

    def test_layout_clamped_inside_client(self):
        l, t, w, h = frame_rect((0, 0, 1920, 1080), 4.0, 1.0, 1.0)
        self.assertTrue(l >= 0 and t >= 0 and l + w <= 1920 and t + h <= 1080)
        l, t, w, h = frame_rect((10, 20, 1920, 1080), 1.0, 0.0, 0.0)
        self.assertTrue(l >= 10 and t >= 20)

    def test_width_capped_at_client(self):
        _, _, w, _ = frame_rect((0, 0, 1920, 1080), 4.0, .5, .5)
        self.assertLessEqual(w, 1920)

    def test_layout_tiny_client(self):
        self.assertIsNone(frame_rect((0, 0, 0, 0), 1, .5, .12))
        self.assertIsNone(frame_rect((0, 0, 100, 30), 1, .5, .12))
        self.assertIsNotNone(frame_rect((0, 0, 320, 200), 1, .5, .12))
        self.assertGreaterEqual(frame_rect((0, 0, 320, 200), 1, .5, .12)[2], MIN_FRAME_W)


class SubRectTests(unittest.TestCase):
    def test_integer_pixels(self):
        self.assertEqual(sub_rect(1000, 400, (0.1, 0.25, 0.9, 0.75)), (100, 100, 900, 300))

    def test_bounds_are_normalised(self):
        for b in (BAR_BOUNDS, FILL_INSET):
            self.assertTrue(0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1)


class PresetTests(unittest.TestCase):
    CLIENT = (0, 0, 1920, 1080)

    def rect(self, name, client=CLIENT, scale=0.8):
        return frame_rect(client, scale, *preset_xy(name, client, scale))

    def test_bottom_center_sits_at_bottom_with_margin(self):
        left, top, w, h = self.rect('bottom-center')
        self.assertAlmostEqual(left + w / 2, 960, delta=1)
        self.assertEqual(1080 - (top + h), round(EDGE_MARGIN * 1080))

    def test_corners_and_top(self):
        _, top, _, _ = self.rect('top-center')
        self.assertEqual(top, round(EDGE_MARGIN * 1080))
        l, _, w, _ = self.rect('bottom-left')
        self.assertEqual(l, round(EDGE_MARGIN * 1080))
        l, _, w, _ = self.rect('top-right')
        self.assertEqual(1920 - (l + w), round(EDGE_MARGIN * 1080))

    def test_every_preset_stays_inside_the_client(self):
        for name in PRESETS:
            for client in ((0, 0, 1280, 720), (30, 20, 3440, 1440)):
                l, t, w, h = self.rect(name, client)
                cx, cy, cw, ch = client
                self.assertTrue(cx <= l and l + w <= cx + cw and cy <= t and t + h <= cy + ch, (name, client))

    def test_too_small_client_does_not_crash(self):
        self.assertEqual(preset_xy('bottom-center', (0, 0, 50, 50), 1.0), (0.5, 0.0))


class WarningPositionTests(unittest.TestCase):
    # Synthetic 300x120 image with a 30 px glow margin above and below the text (text is 60 px tall).
    def test_warning_sits_above_a_lower_frame(self):
        x, y = warning_position((768, 800, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)
        self.assertEqual(x, 768 + 192 - 150)
        self.assertEqual(y + 120 - 30, 800 - round(WARNING_GAP * 125))

    def test_warning_sits_below_an_upper_frame(self):
        x, y = warning_position((768, 130, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)
        self.assertEqual(y + 30, 130 + 125 + round(WARNING_GAP * 125))   # text top just under frame

    def test_below_placement_clamps_to_client_bottom(self):
        # Frame in the upper half of a very short client: the glow may overflow, never the text.
        _, y = warning_position((0, 0, 300, 100), 300, 120, (0, 0, 1000, 210), 30)
        self.assertLessEqual(y + 120 - 30, 210)

    def test_lower_frame_clamp_uses_client_origin(self):
        self.assertEqual(warning_position((768, 60, 384, 125), 300, 120, (0, 50, 1920, 100), 30)[1] >= 50 - 30, True)


class RealWarningPlacementTests(unittest.TestCase):
    """Uses the real render_warning output at default settings (scale 0.8, bottom-center)."""
    OPAQUE = 200

    def test_text_and_opaque_pixels_clear_of_frame(self):
        for preset in ('bottom-center', 'bottom-left', 'top-center', 'top-right'):
          for cw, ch in ((1280, 720), (1920, 1080), (2560, 1440), (3440, 1440)):
            with self.subTest(client=(cw, ch), preset=preset):
                client = (0, 0, cw, ch)
                fx, fy, fw, fh = frame_rect(client, 0.8, *preset_xy(preset, client, 0.8))
                w, h, margin_y, image = compose.render_warning(ch, compose.FONT_PATH, compose.GLOW_PATH)
                x, y = warning_position((fx, fy, fw, fh), w, h, client, margin_y)
                alpha = image.getchannel('A').point(lambda v: 255 if v >= self.OPAQUE else 0)
                bx0, by0, bx1, by1 = alpha.getbbox()
                top, bottom = y + by0, y + by1
                self.assertTrue(bottom <= fy or top >= fy + fh, 'opaque warning pixels overlap the frame')
                self.assertTrue(top >= 0 and bottom <= ch, 'opaque warning pixels leave the client')
