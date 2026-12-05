"""Unit tests for health math and formatting."""
import unittest

from huddidor.health import (CRITICAL, DANGER, NORMAL, display_max, format_health, health_fraction,
                             health_state, hud_visible, in_combat)


class HealthTests(unittest.TestCase):
    def test_fraction_partial_full_zero(self):
        self.assertAlmostEqual(health_fraction(630, 900), 0.7)
        self.assertEqual(health_fraction(900, 900), 1.0)
        self.assertEqual(health_fraction(0, 900), 0.0)

    def test_fraction_unavailable(self):
        for hp, mx in [(None, 900), (float('nan'), 900), (500, None), (500, 0), (-5, 900), (1e30, 900)]:
            self.assertIsNone(health_fraction(hp, mx), (hp, mx))

    def test_display_max_never_below_hp(self):
        self.assertEqual(display_max(950, 900), 950)
        self.assertEqual(health_fraction(950, 900), 1.0)
        self.assertEqual(format_health(950, 900), '950 / 950 (100%)')

    def test_state_boundaries(self):
        self.assertEqual(health_state(0.5), NORMAL)
        self.assertEqual(health_state(0.4999), DANGER)
        self.assertEqual(health_state(0.2), DANGER)
        self.assertEqual(health_state(0.1999), CRITICAL)
        self.assertEqual(health_state(0.0), CRITICAL)

    def test_format_rounding(self):
        self.assertEqual(format_health(630, 900), '630 / 900 (70%)')
        self.assertEqual(format_health(0.4, 900), '1 / 900 (0%)')
        self.assertEqual(format_health(449.9, 900), '450 / 900 (49%)')
        self.assertEqual(format_health(630, 900, show_percentage=False), '630 / 900')
        self.assertEqual(format_health(630, 900, show_hp=False), '70%')
        self.assertEqual(format_health(630, 900, False, False), '')

    def test_percent_never_crosses_state_boundary(self):
        self.assertEqual(format_health(499999.99999, 1e6, show_hp=False), '49%')
        self.assertEqual(format_health(199999.99999, 1e6, show_hp=False), '19%')
        self.assertEqual(format_health(29, 100, show_hp=False), '29%')
        self.assertEqual(format_health(500000, 1e6, show_hp=False), '50%')

    def test_percent_agrees_with_shown_numbers(self):
        # The percentage comes from the displayed (rounded up) HP, so "900 / 900" never says 99%.
        self.assertEqual(format_health(899.6, 900), '900 / 900 (100%)')
        self.assertEqual(format_health(899.6, 900, show_hp=False), '100%')
        self.assertEqual(format_health(629.2, 900), '630 / 900 (70%)')
        self.assertEqual(format_health(0, 0.4), '0 / 1 (0%)')          # tiny max: no division by zero

    def test_shown_hp_never_above_shown_max(self):
        self.assertEqual(format_health(900.4, 900), '901 / 901 (100%)')
        self.assertEqual(format_health(0.4, 0.4), '1 / 1 (100%)')

    def test_visibility_and_combat(self):
        base = dict(in_level=True, started=True, hp=500.0)
        self.assertTrue(hud_visible(dict(base, state='pause')))
        self.assertTrue(hud_visible(dict(base, state='choosePermanentRune')))
        self.assertFalse(in_combat(dict(base, state='pause')))
        self.assertTrue(in_combat(dict(base, state='boss')))
        for hidden in [dict(base, state='defeat'), dict(base, state='win'), dict(base, in_level=False, state='play'),
                       dict(base, state='play', hp=0.0), dict(base, state='play', hp=None), dict(base, state=99),
                   dict(base, state='play', started=False), dict(base, state='play', hp=True),
                   dict(base, state='play', hp=float('inf'))]:
            self.assertFalse(hud_visible(hidden), hidden)


if __name__ == '__main__':
    unittest.main()
