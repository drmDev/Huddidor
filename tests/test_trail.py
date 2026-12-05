import unittest

from huddidor.trail import DamageTrail


class DamageTrailTests(unittest.TestCase):
    def setUp(self):
        self.t = DamageTrail(0.25, 0.6)

    def test_initialises_to_current(self):
        self.assertEqual(self.t.update(0.8, 0.0), 0.8)

    def test_holds_then_drains_to_current(self):
        self.t.update(1.0, 0.0)
        self.assertEqual(self.t.update(0.7, 1.0), 1.0)
        self.assertEqual(self.t.update(0.7, 1.2), 1.0)
        self.assertAlmostEqual(self.t.update(0.7, 1.25 + 0.3), 0.85)
        self.assertEqual(self.t.update(0.7, 1.25 + 0.6), 0.7)

    def test_new_damage_restarts_hold_from_displayed_value(self):
        self.t.update(1.0, 0.0)
        self.t.update(0.7, 1.0)
        shown = self.t.update(0.7, 1.55)
        self.assertAlmostEqual(self.t.update(0.5, 1.55), shown)
        self.assertAlmostEqual(self.t.update(0.5, 1.75), shown)
        self.assertEqual(self.t.update(0.5, 1.55 + 0.25 + 0.6), 0.5)

    def test_healing_never_leaves_trail_below_fill(self):
        self.t.update(1.0, 0.0)
        self.t.update(0.5, 1.0)
        self.assertEqual(self.t.update(0.9, 1.1), 1.0)
        self.assertGreaterEqual(self.t.update(0.95, 1.6), 0.95)
        self.assertEqual(self.t.update(0.95, 1.25 + 0.6), 0.95)

    def test_heal_above_trail_snaps(self):
        self.t.update(0.5, 0.0)
        self.assertEqual(self.t.update(0.8, 0.1), 0.8)

    def test_max_change_syncs_without_trail(self):
        self.t.update(1.0, 0.0)
        self.assertEqual(self.t.update(0.8, 0.1, max_changed=True), 0.8)

    def test_paused_freezes_and_resumes(self):
        self.t.update(1.0, 0.0)
        self.t.update(0.7, 1.0)
        frozen = self.t.update(0.7, 1.55, running=False)
        self.assertEqual(self.t.update(0.7, 5.0, running=False), frozen)
        self.assertAlmostEqual(self.t.update(0.7, 5.0), frozen)
        self.assertEqual(self.t.update(0.7, 5.0 + 0.3), 0.7)

    def test_reset(self):
        self.t.update(1.0, 0.0)
        self.t.update(0.3, 1.0)
        self.t.reset(1.0)
        self.assertEqual(self.t.update(1.0, 1.1), 1.0)

    def test_zero_durations_track_immediately(self):
        t = DamageTrail(0, 0)
        t.update(1.0, 0)
        self.assertEqual(t.update(0.4, 0.01), 0.4)


if __name__ == "__main__":
    unittest.main()
