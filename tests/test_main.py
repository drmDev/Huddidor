import glob
import importlib.util
import os
import unittest

from huddidor.alert import LowHealthAlert
from huddidor.config import Config
from huddidor.controller import HIDDEN, HudController

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# huddidor.py shares its name with the huddidor/ package (which wins on import), so load it by path.
_spec = importlib.util.spec_from_file_location('huddidor_main', os.path.join(ROOT, 'huddidor.py'))
main_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(main_module)


class FakeGame:
    def __init__(self):
        self.closed = False
        self.is_alive = True
        self.alive_calls = 0

    def alive(self):
        self.alive_calls += 1
        return self.is_alive

    def close(self):
        self.closed = True


class FakeLive:
    def __init__(self, script):
        self.script = list(script)
        self.game = FakeGame()

    def read(self):
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        if item == 'DEAD':               # process gone: reads do not raise, they return blanks
            self.game.is_alive = False
            return dict(in_level=False, started=False, state=None, hp=None, stage=None,
                        marks=None, teeth=None, boss=False)
        return dict(in_level=True, started=True, state='play', hp=item, stage=1, marks=0,
                    teeth=0, boss=False)


class FakeReader:
    def __init__(self, game, code_index=None):
        self.game = game
        self.code_index = code_index
        self.error = None
        self.reads = []

    def read(self, state):
        self.reads.append(self.code_index)
        return None


class FakeOverlay:
    def __init__(self):
        self.published = []
        self.alerts = 0
        self.cleared = 0

    def publish(self, state):
        self.published.append(state)

    def alert(self):
        self.alerts += 1

    def clear_alert(self):
        self.cleared += 1


def make_ctx(live, sound=True, alert=True, index_ready=True, **overrides):
    cfg = Config(sound=sound, alert_enabled=alert)
    sounds = []
    lines = []
    lives = [live]
    ctx = main_module.Context(
        config=cfg, slots={}, overlay=FakeOverlay(),
        controller=HudController(LowHealthAlert(cfg.threshold, cfg.recovery) if alert else None),
        live_factory=lambda slots: lives[0],
        reader_factory=FakeReader,
        index_builder=lambda: 'INDEX',
        spawn=(lambda fn: fn()) if index_ready else (lambda fn: None),
        play_sound=lambda: sounds.append(1), out=lines.append, **overrides)
    ctx.sounds, ctx.lines = sounds, lines
    return ctx


class PollOnceTests(unittest.TestCase):
    def run_polls(self, ctx, count):
        for i in range(count):
            main_module.poll_once(ctx, i * 0.05)

    def test_fire_plays_sound_and_alerts_once(self):
        ctx = make_ctx(FakeLive([900.0, 400.0, 300.0, 300.0]))
        self.run_polls(ctx, 4)
        self.assertEqual(len(ctx.sounds), 1)
        self.assertEqual(ctx.overlay.alerts, 1)
        self.assertTrue(any(line.startswith('low health: 400 / 900 HP') for line in ctx.lines), ctx.lines)

    def test_silent_when_sound_disabled(self):
        ctx = make_ctx(FakeLive([900.0, 400.0]), sound=False)
        self.run_polls(ctx, 2)
        self.assertEqual(ctx.sounds, [])
        self.assertEqual(ctx.overlay.alerts, 1)

    def test_alert_disabled_never_fires(self):
        ctx = make_ctx(FakeLive([900.0, 400.0, 100.0]), alert=False)
        self.run_polls(ctx, 3)
        self.assertEqual(ctx.sounds, [])
        self.assertEqual(ctx.overlay.alerts, 0)

    def test_read_error_hides_and_reconnects(self):
        live = FakeLive([900.0, OSError('gone')])
        ctx = make_ctx(live)
        main_module.poll_once(ctx, 0)
        main_module.poll_once(ctx, .05)
        self.assertEqual(ctx.overlay.published[-1], HIDDEN)
        self.assertIsNone(ctx.live)
        self.assertIsNone(ctx.maxhp_reader)
        self.assertTrue(ctx.overlay.cleared)
        self.assertTrue(live.game.closed)
        self.assertFalse(ctx.connected)
        self.assertEqual(sum(l.startswith('lost connection') for l in ctx.lines), 1)

    def test_lost_connection_printed_once_while_game_absent(self):
        ctx = make_ctx(FakeLive([OSError('nope')]))
        self.run_polls(ctx, 3)
        self.assertEqual([l for l in ctx.lines if l.startswith('lost connection')], [])
        self.assertEqual((ctx.overlay.published, ctx.overlay.cleared), ([], 0))

    def test_new_reader_and_index_on_every_attach(self):
        first, second = FakeLive([900.0, OSError('gone')]), FakeLive([900.0])
        lives = [first]
        ctx = make_ctx(first)
        ctx.live_factory = lambda slots: lives[0]
        main_module.poll_once(ctx, 0)
        reader_one = ctx.maxhp_reader
        main_module.poll_once(ctx, .05)
        lives[0] = second
        main_module.poll_once(ctx, .1)
        self.assertIsNot(ctx.maxhp_reader, reader_one)
        self.assertIs(ctx.maxhp_reader.game, second.game)

    def test_publishes_only_on_change(self):
        ctx = make_ctx(FakeLive([900.0]))
        self.run_polls(ctx, 5)
        self.assertEqual(len(ctx.overlay.published), 1)

    def test_reader_skipped_until_index_ready_then_gets_index(self):
        pending = []
        ctx = make_ctx(FakeLive([900.0]), index_ready=False)
        ctx.spawn = pending.append
        self.run_polls(ctx, 2)
        self.assertEqual(ctx.maxhp_reader.reads, [])
        self.assertEqual(len(ctx.overlay.published), 1)       # peak fallback still shows
        for job in pending:
            job()
        main_module.poll_once(ctx, 1.0)
        self.assertEqual(ctx.maxhp_reader.reads, ['INDEX'])

    def test_stale_index_from_previous_attach_ignored(self):
        pending, values = [], []
        first = FakeLive([900.0, OSError('gone')])
        lives = [first]
        ctx = make_ctx(first, index_ready=False)
        ctx.index_builder = lambda: values.pop()
        ctx.spawn = pending.append
        ctx.live_factory = lambda slots: lives[0]
        self.run_polls(ctx, 2)
        lives[0] = FakeLive([900.0])
        main_module.poll_once(ctx, .2)
        self.assertEqual(len(pending), 2)
        values.append('FRESH')
        pending[1]()                    # current attach finishes first
        values.append('STALE')
        pending[0]()                    # the old attach's build finishes late
        main_module.poll_once(ctx, .3)
        self.assertEqual(ctx.maxhp_reader.reads, ['FRESH'])

    def test_clear_alert_debounce_resets(self):
        # hidden at 0.1 (None hp), visible at 0.15, hidden again at 0.2: 0.2 + 0.5 is the deadline
        ctx = make_ctx(FakeLive([900.0, 400.0, None, 300.0, None]))
        for t in (0, .05, .1, .15, .2):
            main_module.poll_once(ctx, t)
        ctx.live.script = [None]
        main_module.poll_once(ctx, .61)         # 0.51 after the FIRST hidden frame, 0.41 after the second
        self.assertEqual(ctx.overlay.cleared, 0)
        main_module.poll_once(ctx, .71)
        self.assertEqual(ctx.overlay.cleared, 1)

    def test_clear_alert_after_half_second_hidden(self):
        ctx = make_ctx(FakeLive([900.0, 400.0, None]))
        main_module.poll_once(ctx, 0)
        main_module.poll_once(ctx, .05)
        main_module.poll_once(ctx, .1)
        main_module.poll_once(ctx, .4)
        self.assertEqual(ctx.overlay.cleared, 0)
        main_module.poll_once(ctx, .61)
        self.assertEqual(ctx.overlay.cleared, 1)
        main_module.poll_once(ctx, 1.0)
        self.assertEqual(ctx.overlay.cleared, 1)

    def test_fallback_reason_printed_once(self):
        ctx = make_ctx(FakeLive([900.0]))

        def reader(game, code_index=None):
            r = FakeReader(game, code_index)
            r.error = 'PlayerSettings not found yet'
            return r
        ctx.reader_factory = reader
        self.run_polls(ctx, 4)
        self.assertEqual(sum('max HP' in l for l in ctx.lines), 1)


class LivenessTests(unittest.TestCase):
    def test_dead_process_without_exception_drops_connection(self):
        live = FakeLive([900.0, 'DEAD'])
        ctx = make_ctx(live)
        main_module.poll_once(ctx, 0)
        old_reader = ctx.maxhp_reader
        main_module.poll_once(ctx, .05)
        self.assertEqual(ctx.overlay.published[-1], HIDDEN)
        self.assertTrue(ctx.overlay.cleared)
        self.assertEqual(sum(l.startswith('lost connection') for l in ctx.lines), 1)
        self.assertTrue(live.game.closed)
        self.assertIsNone(ctx.live)
        replacement = FakeLive([900.0])
        ctx.live_factory = lambda slots: replacement
        main_module.poll_once(ctx, .1)
        self.assertIs(ctx.live, replacement)
        self.assertIsNot(ctx.maxhp_reader, old_reader)
        self.assertIs(ctx.maxhp_reader.game, replacement.game)

    def test_alive_game_not_dropped(self):
        live = FakeLive([900.0])
        ctx = make_ctx(live)
        for i in range(60):
            main_module.poll_once(ctx, i * 0.05)
        self.assertIsNotNone(ctx.live)
        self.assertEqual([l for l in ctx.lines if l.startswith('lost')], [])

    def test_liveness_probe_is_rate_limited(self):
        live = FakeLive([900.0])
        ctx = make_ctx(live)
        for i in range(40):                     # 2.0 s of polls at 50 ms
            main_module.poll_once(ctx, i * 0.05)
        self.assertTrue(1 <= live.game.alive_calls <= 3, live.game.alive_calls)

    def test_blank_state_probes_immediately(self):
        live = FakeLive([900.0, 'DEAD'])
        ctx = make_ctx(live)
        main_module.poll_once(ctx, 0)
        calls = live.game.alive_calls
        main_module.poll_once(ctx, .05)         # well inside the 1 s window, but state is blank
        self.assertGreater(live.game.alive_calls, calls)
        self.assertIsNone(ctx.live)


class AttachThrottleTests(unittest.TestCase):
    def test_attach_at_most_once_per_second_while_game_absent(self):
        attempts = []
        ctx = make_ctx(FakeLive([OSError('not running')]))
        absent = ctx.live_factory
        ctx.live_factory = lambda slots: attempts.append(1) or absent(slots)
        for i in range(60):                     # 3.0 s of polls at 50 ms
            main_module.poll_once(ctx, i * 0.05)
        self.assertEqual(len(attempts), 3)      # t = 0, 1, 2

    def test_attaches_within_a_second_once_the_game_appears(self):
        ctx = make_ctx(FakeLive([OSError('not running')]))
        main_module.poll_once(ctx, 0.0)
        main_module.poll_once(ctx, 0.05)
        game = FakeLive([900.0])
        ctx.live_factory = lambda slots: game  # the game starts at t = 0.1
        t = 0.1
        while not ctx.connected and t < 5:
            main_module.poll_once(ctx, t)
            t += 0.05
        self.assertTrue(ctx.connected)
        self.assertLessEqual(t - 0.05 - 0.1, 1.0 + 1e-9)

    def test_lost_connection_retries_immediately(self):
        first = FakeLive([900.0, OSError('gone')])
        ctx = make_ctx(first)
        main_module.poll_once(ctx, 0.0)
        main_module.poll_once(ctx, 0.05)       # drop
        ctx.live_factory = lambda slots: FakeLive([900.0])
        main_module.poll_once(ctx, 0.1)
        self.assertTrue(ctx.connected)


class HudDisabledTests(unittest.TestCase):
    def test_disabled_exits_zero_without_starting(self):
        path = os.path.join(os.environ.get('TEMP', '.'), 'huddidor_disabled_test.ini')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('[hud]\nenabled = false\n')
        try:
            self.assertEqual(main_module.main([], config_path=path, out=lambda text: None), 0)
        finally:
            os.remove(path)


class ReadOnlyTests(unittest.TestCase):
    def test_no_write_apis_anywhere(self):
        paths = (glob.glob(os.path.join(ROOT, 'huddidor', '**', '*.py'), recursive=True)
                 + glob.glob(os.path.join(ROOT, 'tools', '*.py')) + [os.path.join(ROOT, 'huddidor.py')])
        self.assertIn(os.path.join(ROOT, 'huddidor.py'), paths)
        self.assertIn(os.path.join(ROOT, 'tools', 'probe_maxhp.py'), paths)
        self.assertIn(os.path.join(ROOT, 'tools', 'prepare_assets.py'), paths)
        for path in paths:
            with open(path, encoding='utf-8') as file:
                text = file.read()
            for banned in ('WriteProcessMemory', 'pymem', 'write_float', 'VirtualProtectEx'):
                self.assertNotIn(banned, text, path)


if __name__ == '__main__':
    unittest.main()
