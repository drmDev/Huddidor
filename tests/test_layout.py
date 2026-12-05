import unittest

from huddidor.layout import (BAR_BOUNDS, FILL_INSET, FRAME_ASPECT, MIN_FRAME_W, frame_rect,
                             sub_rect, warning_position)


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
    def test_warning_sits_above_frame_and_clamps(self):
        x, y = warning_position((768, 130, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)
        self.assertEqual(x, 768 + 192 - 150)
        self.assertTrue(y + 120 - 30 <= 130)
        self.assertEqual(warning_position((768, 0, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)[1], 0)

    def test_clamp_uses_client_origin(self):
        self.assertEqual(warning_position((768, 60, 384, 125), 300, 120, (0, 50, 1920, 1080), 30)[1], 50)


if __name__ == '__main__':
    unittest.main()
