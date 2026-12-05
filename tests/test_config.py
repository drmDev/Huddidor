import os
import tempfile
import unittest

from huddidor.config import Config, load_config

SPEC_INI = """
[hud]
enabled = true
scale = 0.8
position = bottom-center
show_hp = true
show_percentage = true
show_threshold_markers = true

[damage_trail]
enabled = true
hold_duration = 0.25
drain_duration = 0.6

[low_health_alert]
enabled = true
threshold = 0.5
recovery_threshold = 0.6
duration = 2.0
sound = true
"""


def load_text(text):
    fd, path = tempfile.mkstemp(suffix='.ini')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        return load_config(path)
    finally:
        os.remove(path)


def load(sections):
    text = ''
    for name, keys in sections.items():
        text += '[%s]\n' % name + ''.join('%s = %s\n' % kv for kv in keys.items())
    return load_text(text)


class ConfigTests(unittest.TestCase):
    def test_missing_file_gives_defaults(self):
        self.assertEqual(load_config('nope.ini'), (Config(), []))

    def test_spec_example_parses(self):
        self.assertEqual(load_text(SPEC_INI), (Config(), []))

    def test_shipped_ini_parses_to_defaults(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual(load_config(os.path.join(root, 'huddidor.ini')), (Config(), []))

    def test_partial_file_fills_defaults(self):
        cfg, warnings = load(dict(hud=dict(scale='1.5')))
        self.assertEqual(cfg, Config(scale=1.5))
        self.assertEqual(warnings, [])

    def test_valid_values_are_read(self):
        cfg, warnings = load(dict(
            hud=dict(enabled='no', x='0.25', y='0.9', show_hp='off'),
            damage_trail=dict(enabled='0', hold_duration='1', drain_duration='2.5'),
            low_health_alert=dict(threshold='0.3', recovery_threshold='0.8', duration='4', sound='no')))
        self.assertEqual(cfg, Config(hud_enabled=False, x=0.25, y=0.9, show_hp=False, trail_enabled=False,
                                     hold=1.0, drain=2.5, threshold=0.3, recovery=0.8, duration=4.0,
                                     sound=False))
        self.assertEqual(warnings, [])

    def test_invalid_values_fall_back_with_warnings(self):
        cfg, warnings = load(dict(hud=dict(scale='huge', x='1.7'), damage_trail=dict(hold_duration='-1')))
        self.assertEqual((cfg.scale, cfg.x, cfg.hold), (0.8, None, 0.25))
        self.assertEqual(len(warnings), 3)
        for key in ('hud.scale', 'hud.x', 'damage_trail.hold_duration'):
            self.assertEqual(sum(key in w for w in warnings), 1)

    def test_position_preset(self):
        cfg, w = load(dict(hud=dict(position=' Top-Right ')))
        self.assertEqual((cfg.position, w), ('top-right', []))
        cfg, w = load(dict(hud=dict(position='middle')))
        self.assertEqual(cfg.position, 'bottom-center')
        self.assertEqual(len(w), 1)
        self.assertIn('hud.position', w[0])

    def test_range_edges(self):
        cfg, w = load(dict(hud=dict(scale='4.0', x='0', y='1'), damage_trail=dict(hold_duration='5', drain_duration='0')))
        self.assertEqual((cfg.scale, cfg.x, cfg.y, cfg.hold, cfg.drain), (4.0, 0.0, 1.0, 5.0, 0.0))
        self.assertEqual(w, [])
        _, w = load(dict(hud=dict(scale='0.2'), damage_trail=dict(drain_duration='5.1')))
        self.assertEqual(len(w), 2)

    def test_nan_and_inf_rejected(self):
        cfg, w = load(dict(hud=dict(scale='nan', y='inf')))
        self.assertEqual((cfg.scale, cfg.y), (0.8, None))
        self.assertEqual(len(w), 2)

    def test_bad_alert_thresholds_use_alert_defaults(self):
        cfg, w = load(dict(low_health_alert=dict(threshold='0.7', recovery_threshold='0.6')))
        self.assertEqual((cfg.threshold, cfg.recovery), (0.5, 0.6))
        self.assertTrue(w)

    def test_bad_alert_duration(self):
        cfg, w = load(dict(low_health_alert=dict(duration='0')))
        self.assertEqual(cfg.duration, 2.0)
        self.assertEqual(len(w), 1)

    def test_booleans(self):
        for text in ('false', 'no', '0', 'off'):
            cfg, w = load(dict(hud=dict(enabled=text), low_health_alert=dict(sound=text)))
            self.assertFalse(cfg.hud_enabled)
            self.assertFalse(cfg.sound)
            self.assertEqual(w, [])
        cfg, w = load(dict(hud=dict(enabled='maybe')))
        self.assertTrue(cfg.hud_enabled)
        self.assertEqual(len(w), 1)
        self.assertIn('hud.enabled', w[0])

    def test_unparsable_file_gives_defaults_and_one_warning(self):
        cfg, w = load_text('this is not an ini file\n[hud\n')
        self.assertEqual(cfg, Config())
        self.assertEqual(len(w), 1)

    def test_inline_comments_are_ignored(self):
        cfg, warnings = load_text('[hud]\nscale = 1.5 ; note\nshow_hp = false # hidden\n'
                                  '[low_health_alert]\nduration = 3 ;\n')
        self.assertEqual((cfg.scale, cfg.show_hp, cfg.duration, warnings), (1.5, False, 3.0, []))

    def test_config_is_frozen(self):
        with self.assertRaises(Exception):
            Config().scale = 2.0


if __name__ == '__main__':
    unittest.main()
