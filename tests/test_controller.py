"""Unit tests for the HUD controller: visibility, run tracking and warning triggers."""
import unittest

from huddidor.alert import LowHealthAlert
from huddidor.controller import HIDDEN, HudController, HudState


def s(hp, state='play', started=True, in_level=True, stage=0):
    return dict(hp=hp, state=state, started=started, in_level=in_level, stage=stage)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.c = HudController(LowHealthAlert())

    def test_visible_state_carries_hp_and_max(self):
        hud, fire = self.c.update(s(630.0), 900.0)
        self.assertEqual((hud.visible, hud.combat, hud.hp, hud.max_hp, fire), (True, True, 630.0, 900.0, False))

    def test_fires_once_and_not_in_menu(self):
        self.c.update(s(900.0), 900.0)
        self.assertTrue(self.c.update(s(400.0), 900.0)[1])
        self.assertFalse(self.c.update(s(300.0), 900.0)[1])
        c = HudController(LowHealthAlert())
        self.assertFalse(c.update(s(100.0, in_level=False), 900.0)[1])

    def test_pause_keeps_hud_visible_without_combat(self):
        hud, fire = self.c.update(s(500.0, state='pause'), 900.0)
        self.assertTrue(hud.visible)
        self.assertFalse(hud.combat)
        self.assertFalse(fire)
        self.assertFalse(self.c.clear_warning)

    def test_pause_healing_rearms(self):
        self.c.update(s(900.0), 900.0)
        self.assertTrue(self.c.update(s(400.0), 900.0)[1])
        self.c.update(s(800.0, state='pause'), 900.0)
        self.assertTrue(self.c.update(s(400.0), 900.0)[1])

    def test_defeat_hides_and_clears(self):
        hud, _ = self.c.update(s(0.0, state='defeat'), 900.0)
        self.assertFalse(hud.visible)
        self.assertTrue(self.c.clear_warning)

    def test_dead_in_level_clears(self):
        self.c.update(s(0.0), 900.0)
        self.assertTrue(self.c.clear_warning)

    def test_run_ended_clears(self):
        self.c.update(s(500.0, started=False, in_level=False), 900.0)
        self.assertTrue(self.c.clear_warning)

    def test_normal_play_does_not_clear(self):
        self.c.update(s(400.0), 900.0)
        self.assertFalse(self.c.clear_warning)

    def test_new_run_resets_alert_and_bumps_run_id(self):
        self.c.update(s(900.0), 900.0)
        self.c.update(s(400.0), 900.0)
        first = self.c.update(s(400.0), 900.0)[0].run_id
        self.c.update(s(0.0, started=False, in_level=False), None)
        hud, _ = self.c.update(s(600.0), 600.0)
        self.assertEqual(hud.run_id, first + 1)
        self.assertTrue(self.c.update(s(250.0), 600.0)[1])

    def test_stage_decrease_is_new_run(self):
        self.c.update(s(900.0, stage=3), 900.0)
        self.assertTrue(self.c.update(s(400.0, stage=3), 900.0)[1])
        first = self.c.update(s(400.0, stage=3), 900.0)[0].run_id
        hud, _ = self.c.update(s(900.0, stage=0), 900.0)
        self.assertEqual(hud.run_id, first + 1)
        self.assertTrue(self.c.update(s(400.0, stage=0), 900.0)[1])

    def test_stage_increase_is_same_run(self):
        first = self.c.update(s(900.0, stage=1), 900.0)[0].run_id
        self.assertEqual(self.c.update(s(900.0, stage=2), 900.0)[0].run_id, first)

    def test_invalid_hp_hides_and_does_not_fire(self):
        for bad in (None, float('nan'), -1.0, 1e30):
            hud, fire = self.c.update(s(bad), 900.0)
            self.assertEqual((hud.visible, fire), (False, False), bad)

    def test_missing_max_falls_back_to_peak(self):
        self.c.update(s(800.0), None)
        hud, _ = self.c.update(s(400.0), None)
        self.assertEqual(hud.max_hp, 800.0)

    def test_hp_above_max_never_exceeds_full(self):
        hud, _ = self.c.update(s(1000.0), 900.0)
        self.assertEqual((hud.hp, hud.max_hp), (1000.0, 1000.0))

    def test_memory_unavailable_is_hidden(self):
        self.assertEqual(self.c.update(None, 900.0), (HIDDEN, False))
        self.assertTrue(self.c.clear_warning)

    def test_disconnect_hides_and_resets(self):
        before = self.c.update(s(900.0), 900.0)[0].run_id
        self.c.update(s(400.0), 900.0)
        self.assertEqual(self.c.disconnect(), HIDDEN)
        after = self.c.update(s(900.0), 900.0)[0].run_id
        self.assertGreater(after, before)            # a new run id is what resets the damage trail
        self.assertTrue(self.c.update(s(400.0), 900.0)[1])

    def test_alert_disabled(self):
        c = HudController(None)
        c.update(s(900.0), 900.0)
        hud, fire = c.update(s(100.0), 900.0)
        self.assertTrue(hud.visible)
        self.assertFalse(fire)

    def test_hidden_default(self):
        self.assertEqual(HIDDEN, HudState())
        self.assertFalse(HIDDEN.visible)


if __name__ == '__main__':
    unittest.main()
