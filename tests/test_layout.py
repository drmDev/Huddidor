import unittest

from huddidor import compose
from huddidor.layout import (BAR_BOUNDS, FILL_INSET, FRAME_ASPECT, MIN_FRAME_W, WARNING_GAP,
                             frame_rect, sub_rect, warning_position)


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


class WarningPositionTests(unittest.TestCase):
    # Synthetic 300x120 image with a 30 px glow margin above and below the text (text is 60 px tall).
    def test_warning_sits_above_frame(self):
        x, y = warning_position((768, 130, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)
        self.assertEqual(x, 768 + 192 - 150)
        self.assertEqual(y + 120 - 30, 130 - round(WARNING_GAP * 125))

    def test_clamp_keeps_text_top_in_client_glow_may_overflow(self):
        # Frame at the client top: the TEXT top is clamped to the client top; the glow margin
        # above it may extend past the client edge (layered windows allow that).
        self.assertEqual(warning_position((768, 0, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)[1], -30)

    def test_clamp_uses_client_origin(self):
        self.assertEqual(warning_position((768, 60, 384, 125), 300, 120, (0, 50, 1920, 1080), 30)[1], 50 - 30)


class RealWarningPlacementTests(unittest.TestCase):
    """Uses the real render_warning output at default settings (scale 1, x 0.5, y 0.12)."""
    OPAQUE = 200

    def test_text_and_opaque_pixels_clear_of_frame(self):
        for cw, ch in ((1280, 720), (1920, 1080), (2560, 1440), (3440, 1440)):
            with self.subTest(client=(cw, ch)):
                client = (0, 0, cw, ch)
                fx, fy, fw, fh = frame_rect(client, 1.0, 0.5, 0.12)
                w, h, margin_y, image = compose.render_warning(ch, compose.FONT_PATH, compose.GLOW_PATH)
                x, y = warning_position((fx, fy, fw, fh), w, h, client, margin_y)
                gap = round(WARNING_GAP * fh)
                self.assertEqual(y + h - margin_y, fy - gap)          # text bottom: gap above frame
                self.assertGreaterEqual(y + margin_y, 0)              # text top inside the client
                alpha = image.getchannel('A').point(lambda v: 255 if v >= self.OPAQUE else 0)
                bx0, by0, bx1, by1 = alpha.getbbox()
                self.assertLessEqual(y + by1, fy, 'opaque warning pixels overlap the frame')
                overlap_x = x + bx0 < fx + fw and x + bx1 > fx
                self.assertTrue(overlap_x)                            # centred over the frame


if __name__ == '__main__':
    unittest.main()
