"""Unit tests for OverlayModel: the per-tick overlay decisions, driven without any windows."""
import unittest

from huddidor.config import Config
from huddidor.controller import HIDDEN, HudState
from huddidor.health import DANGER, NORMAL
from huddidor import layout
from huddidor.layout import frame_rect
from huddidor.overlay import OverlayModel

RECT = (100, 50, 1600, 900)


def hs(hp, combat=True, max_hp=900.0, run_id=1):
    return HudState(True, combat, float(hp), float(max_hp), run_id)


VISIBLE = hs(900)


class OverlayModelTests(unittest.TestCase):
    def setUp(self):
        self.m = OverlayModel(Config())

    def test_shown_when_visible_and_focused(self):
        f = self.m.tick(VISIBLE, RECT, True, 0.0, [])
        self.assertTrue(f.hud_visible)
        self.assertEqual(f.frame_rect, frame_rect(RECT, 0.8, 0.5, layout.preset_xy("bottom-center", RECT, 0.8)[1]))
        self.assertEqual((f.fraction, f.trail, f.text, f.health_state), (1.0, 1.0, '900 / 900 (100%)', NORMAL))

    def test_hidden_when_unfocused_or_minimized(self):
        self.assertFalse(self.m.tick(VISIBLE, RECT, False, 0.0, []).hud_visible)
        self.assertFalse(self.m.tick(VISIBLE, None, True, 0.0, []).hud_visible)

    def test_unfocused_shown_when_focus_not_required(self):
        m = OverlayModel(Config(), require_focus=False)
        self.assertTrue(m.tick(VISIBLE, RECT, False, 0.0, []).hud_visible)

    def test_hidden_when_client_too_small(self):
        self.assertFalse(self.m.tick(VISIBLE, (0, 0, 100, 900), True, 0.0, []).hud_visible)

    def test_hidden_when_hud_disabled(self):
        m = OverlayModel(Config(hud_enabled=False))
        self.assertFalse(m.tick(VISIBLE, RECT, True, 0.0, []).hud_visible)

    def test_hidden_state_never_shows_values(self):
        f = self.m.tick(HIDDEN, RECT, True, 0, [])
        self.assertFalse(f.hud_visible)
        self.assertEqual(f.text, '')

    def test_text_follows_config(self):
        m = OverlayModel(Config(show_hp=False))
        self.assertEqual(m.tick(hs(630), RECT, True, 0.0, []).text, '70%')

    def test_trail_follows_damage_in_real_time(self):
        self.m.tick(hs(900), RECT, True, 0.0, [])
        f = self.m.tick(hs(630), RECT, True, 0.1, [])
        self.assertAlmostEqual(f.fraction, 0.7)
        self.assertEqual(f.trail, 1.0)
        self.assertAlmostEqual(self.m.tick(hs(630), RECT, True, 1.0, []).trail, 0.7)

    def test_trail_uses_configured_timing(self):
        m = OverlayModel(Config(hold=0.0, drain=0.0))
        m.tick(hs(900), RECT, True, 0.0, [])
        self.assertAlmostEqual(m.tick(hs(630), RECT, True, 0.1, []).trail, 0.7)

    def test_trail_frozen_while_paused(self):
        self.m.tick(hs(900), RECT, True, 0.0, [])
        self.assertEqual(self.m.tick(hs(630, combat=False), RECT, True, 0.1, []).trail, 1.0)
        self.assertEqual(self.m.tick(hs(630, combat=False), RECT, True, 5.0, []).trail, 1.0)
        self.assertEqual(self.m.tick(hs(630, combat=False), RECT, True, 9.0, []).trail, 1.0)

    def test_new_run_resets_trail(self):
        self.m.tick(hs(900), RECT, True, 0.0, [])
        self.m.tick(hs(630), RECT, True, 0.1, [])
        f = self.m.tick(hs(450, run_id=2), RECT, True, 0.15, [])
        self.assertAlmostEqual(f.trail, f.fraction)
        self.assertAlmostEqual(f.fraction, 0.5)

    def test_max_change_syncs_trail(self):
        self.m.tick(hs(900), RECT, True, 0.0, [])
        f = self.m.tick(hs(900, max_hp=1200.0), RECT, True, 0.1, [])
        self.assertAlmostEqual(f.trail, 0.75)
        self.assertAlmostEqual(f.fraction, 0.75)

    def test_hidden_ticks_do_not_disturb_trail(self):
        self.m.tick(hs(900), RECT, True, 0.0, [])
        self.m.tick(HIDDEN, RECT, True, 0.05, [])
        self.assertEqual(self.m.tick(hs(630), RECT, True, 0.1, []).trail, 1.0)

    def test_health_state_follows_fraction(self):
        self.assertEqual(self.m.tick(hs(400), RECT, True, 0.0, []).health_state, DANGER)

    def test_trail_disabled_tracks_fill(self):
        m = OverlayModel(Config(trail_enabled=False))
        m.tick(hs(900), RECT, True, 0.0, [])
        f = m.tick(hs(630), RECT, True, 0.1, [])
        self.assertAlmostEqual(f.trail, f.fraction)
        self.assertAlmostEqual(f.trail, 0.7)

    def test_no_warning_without_start(self):
        self.assertEqual(self.m.tick(hs(400), RECT, True, 0.0, []).warning_alpha, 0)

    def test_warning_alpha_and_expiry(self):
        self.m.tick(hs(400), RECT, True, 0.0, [('start',)])
        self.assertGreater(self.m.tick(hs(400), RECT, True, 1.0, []).warning_alpha, 0)
        self.assertEqual(self.m.tick(hs(400), RECT, True, 2.1, []).warning_alpha, 0)

    def test_warning_restart(self):
        self.m.tick(hs(400), RECT, True, 0.0, [('start',)])
        self.m.tick(hs(400), RECT, True, 1.5, [('start',)])
        self.assertGreater(self.m.tick(hs(400), RECT, True, 2.5, []).warning_alpha, 0)

    def test_warning_hidden_outside_combat_and_cleared(self):
        self.m.tick(hs(400), RECT, True, 0.0, [('start',)])
        self.assertEqual(self.m.tick(hs(400, combat=False), RECT, True, 1.0, []).warning_alpha, 0)
        self.assertEqual(self.m.tick(hs(400), RECT, False, 1.1, []).warning_alpha, 0)
        self.assertEqual(self.m.tick(HIDDEN, RECT, True, 1.15, []).warning_alpha, 0)
        # the real-time clock kept running while hidden: still inside the 2 s window
        self.assertGreater(self.m.tick(hs(400), RECT, True, 1.2, []).warning_alpha, 0)
        self.assertEqual(self.m.tick(hs(400), RECT, True, 1.3, [('clear',)]).warning_alpha, 0)
        self.assertEqual(self.m.tick(hs(400), RECT, True, 1.4, []).warning_alpha, 0)

    def test_warning_clock_runs_while_hidden(self):
        self.m.tick(hs(400), RECT, True, 0.0, [('start',)])
        self.m.tick(hs(400, combat=False), RECT, True, 1.0, [])
        self.assertEqual(self.m.tick(hs(400), RECT, True, 2.5, []).warning_alpha, 0)

    def test_warning_uses_configured_duration(self):
        m = OverlayModel(Config(duration=4.0))
        m.tick(hs(400), RECT, True, 0.0, [('start',)])
        self.assertGreater(m.tick(hs(400), RECT, True, 3.0, []).warning_alpha, 0)

    def test_warning_unfocused_shown_when_focus_not_required(self):
        m = OverlayModel(Config(), require_focus=False)
        m.tick(hs(400), RECT, False, 0.0, [('start',)])
        self.assertGreater(m.tick(hs(400), RECT, False, 1.0, []).warning_alpha, 0)

    def test_warning_needs_game_rect(self):
        self.m.tick(hs(400), RECT, True, 0.0, [('start',)])
        self.assertEqual(self.m.tick(hs(400), None, True, 1.0, []).warning_alpha, 0)


class FakeWindow:
    def __init__(self, name):
        self.name = name
        self.failed = False
        self.visible = False
        self.calls = []

    def update(self, data, size, pos, alpha=1.0):
        self.calls.append(('update', data, size, pos, alpha))
        self.visible = True
        return True

    def move(self, pos):
        self.calls.append(('move', pos))
        return True

    def hide(self):
        self.calls.append(('hide',))
        self.visible = False


class OverlayRenderTests(unittest.TestCase):
    """Overlay drawing decisions with fake windows (no Win32 windows are created)."""

    def setUp(self):
        from huddidor import compose
        from huddidor.overlay import Frame, Overlay
        self.Frame = Frame
        self.o = Overlay(Config())
        self.o._layers = compose.HudLayers()
        self.o._hud = FakeWindow('hud')
        self.o._warning = FakeWindow('warning')

    def frame(self, rect=(10, 20, 320, 105), fraction=0.7, alpha=0.0):
        return self.Frame(True, rect, fraction, 1.0, '630 / 900 (70%)', NORMAL, alpha)

    def test_move_only_does_not_recompose(self):
        self.o._draw_hud(self.frame())
        self.o._draw_hud(self.frame())
        self.o._draw_hud(self.frame(rect=(40, 60, 320, 105)))
        kinds = [c[0] for c in self.o._hud.calls]
        self.assertEqual(kinds, ['update', 'move'])
        self.assertEqual(self.o.stats['hud_uploads'], 1)

    def test_changed_fill_recomposes(self):
        self.o._draw_hud(self.frame())
        self.o._draw_hud(self.frame(fraction=0.5))
        self.assertEqual(self.o.stats['hud_uploads'], 2)
        first, second = self.o._hud.calls
        self.assertIsNot(first[1], second[1])

    def test_hidden_frame_hides_and_reshows_without_recompose(self):
        self.o._draw_hud(self.frame())
        self.o._draw_hud(self.frame()._replace(hud_visible=False))
        self.o._draw_hud(self.frame())
        self.assertEqual([c[0] for c in self.o._hud.calls], ['update', 'hide', 'update'])
        self.assertEqual(self.o.stats['hud_uploads'], 1)

    def test_warning_rendered_once_per_client_height(self):
        rect = (0, 0, 1600, 900)
        f = self.frame(rect=frame_rect(rect, 1.0, 0.5, 0.12), alpha=0.8)
        self.o._draw_warning(f, rect)
        self.o._draw_warning(f._replace(warning_alpha=0.4), rect)
        self.assertEqual(self.o.stats['warning_renders'], 1)
        self.o._draw_warning(f, (0, 0, 1600, 700))
        self.assertEqual(self.o.stats['warning_renders'], 2)
        self.o._draw_warning(f._replace(warning_alpha=0.0), rect)
        self.assertEqual(self.o._warning.calls[-1], ('hide',))

    def test_render_error_disables_only_that_window(self):
        import contextlib
        import io
        self.o._layers = None
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.o._draw_hud(self.frame())
        self.assertIn('hud window disabled', out.getvalue())
        self.assertTrue(self.o._hud.failed)
        self.assertFalse(self.o._warning.failed)


class GameWindowTests(unittest.TestCase):
    """GameWindow with injected lookups: only a window owned by KORRIDOR.exe counts."""

    def make(self, windows, owners, alive=None):
        from huddidor.overlay import GameWindow
        self.now = [100.0]
        self.finds = 0
        self.alive = alive if alive is not None else set(windows)

        def find_all(title):
            self.finds += 1
            return [hwnd for hwnd in windows if hwnd in self.alive]
        return GameWindow(find_all=find_all, owner_exe=lambda hwnd: owners.get(hwnd),
                          is_window=lambda hwnd: hwnd in self.alive, clock=lambda: self.now[0])

    def test_title_match_in_wrong_process_is_ignored(self):
        self.assertIsNone(self.make([11], {11: 'explorer.exe'}).hwnd())

    def test_window_of_game_process_is_used(self):
        self.assertEqual(self.make([11], {11: 'KORRIDOR.exe'}).hwnd(), 11)

    def test_skips_explorer_window_listed_first(self):
        self.assertEqual(self.make([11, 22], {11: 'explorer.exe', 22: 'korridor.EXE'}).hwnd(), 22)

    def test_cached_hwnd_revalidated(self):
        window = self.make([22], {22: 'KORRIDOR.exe'})
        self.assertEqual(window.hwnd(), 22)
        self.now[0] += 0.5
        self.assertEqual(window.hwnd(), 22)
        self.assertEqual(self.finds, 1)                 # cached inside the recheck interval
        self.alive.discard(22)
        self.assertIsNone(window.hwnd())                # destroyed window: looked up again at once
        self.assertEqual(self.finds, 2)

    def test_periodic_recheck_drops_reused_hwnd(self):
        owners = {22: 'KORRIDOR.exe'}
        window = self.make([22], owners)
        self.assertEqual(window.hwnd(), 22)
        owners[22] = 'notepad.exe'
        self.now[0] += 1.1
        self.assertIsNone(window.hwnd())

    def test_absent_game_rechecked_once_per_second(self):
        windows, owners = [], {}
        from huddidor.overlay import GameWindow
        now, finds = [0.0], []
        window = GameWindow(find_all=lambda title: finds.append(1) or list(windows),
                            owner_exe=owners.get, is_window=lambda h: True, clock=lambda: now[0])
        for _ in range(10):
            window.hwnd()
            now[0] += 0.05
        self.assertEqual(len(finds), 1)
        windows.append(33)
        owners[33] = 'KORRIDOR.exe'
        now[0] = 1.01
        self.assertEqual(window.hwnd(), 33)

    def test_rect_needs_validated_window(self):
        from huddidor import overlay
        window = self.make([11], {11: 'explorer.exe'})
        self.assertIsNone(overlay.game_rect(window))
        self.assertFalse(overlay.game_is_foreground(window))


class SourceHygieneTests(unittest.TestCase):
    def test_overlay_modules_never_mention_memory_writes(self):
        import os
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'huddidor')
        for name in ('overlay.py', 'layered.py'):
            with open(os.path.join(root, name), encoding='utf-8') as f:
                text = f.read().lower()
            for word in ('pymem', 'writeprocessmemory', 'write_float', 'virtualprotectex'):
                self.assertNotIn(word, text, name)


if __name__ == '__main__':
    unittest.main()
