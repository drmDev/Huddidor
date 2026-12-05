"""User configuration: huddidor.ini -> frozen Config plus a list of warning lines."""
import configparser
import math
import os
from dataclasses import dataclass
from typing import Optional

from huddidor import alert, layout


@dataclass(frozen=True)
class Config:
    hud_enabled: bool = True
    scale: float = 0.8
    position: str = 'bottom-center'
    x: Optional[float] = None  # None: taken from the position preset
    y: Optional[float] = None
    show_hp: bool = True
    show_percentage: bool = True
    show_threshold_markers: bool = True
    trail_enabled: bool = True
    hold: float = 0.25
    drain: float = 0.6
    alert_enabled: bool = True
    threshold: float = alert.DEFAULTS['threshold']
    recovery: float = alert.DEFAULTS['recovery_threshold']
    duration: float = alert.DEFAULTS['duration']
    sound: bool = True


def _bool(parser, section, key, default, warnings):
    try:
        return parser.getboolean(section, key, fallback=default)
    except ValueError:
        warnings.append('%s.%s: not a boolean (got %r); using %r'
                        % (section, key, parser.get(section, key), default))
        return default


def _position(parser, default, warnings):
    raw = parser.get('hud', 'position', fallback=default).strip().lower()
    if raw in layout.PRESETS:
        return raw
    warnings.append('hud.position: expected one of %s (got %r); using %r'
                    % (', '.join(layout.PRESETS), raw, default))
    return default


def _float(parser, section, key, default, warnings, lo=None, hi=None):
    if not parser.has_option(section, key):
        return default
    raw = parser.get(section, key)
    try:
        value = float(raw)
        ok = math.isfinite(value) and (lo is None or lo <= value) and (hi is None or value <= hi)
    except ValueError:
        ok = False
    if not ok:
        rng = '' if lo is None else ' between %g and %g' % (lo, hi)
        warnings.append('%s.%s: expected a number%s (got %r); using %r' % (section, key, rng, raw, default))
        return default
    return value


def load_config(path):
    """Read the INI at path. Returns (Config, warnings); problems fall back to defaults."""
    d = Config()
    if not os.path.isfile(path):
        return d, []
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(';', '#'))
    try:
        with open(path, encoding='utf-8-sig') as f:
            parser.read_file(f)
    except (configparser.Error, OSError, UnicodeDecodeError) as exc:
        return d, ['%s: cannot read config (%s); using defaults' % (os.path.basename(path), exc)]

    w = []
    threshold = _float(parser, 'low_health_alert', 'threshold', d.threshold, w)
    recovery = _float(parser, 'low_health_alert', 'recovery_threshold', d.recovery, w)
    duration = _float(parser, 'low_health_alert', 'duration', d.duration, w)
    threshold, recovery, duration, warning = alert.validate_settings(threshold, recovery, duration)
    if warning:
        w.append(warning)
    cfg = Config(
        hud_enabled=_bool(parser, 'hud', 'enabled', d.hud_enabled, w),
        scale=_float(parser, 'hud', 'scale', d.scale, w, 0.25, 4.0),
        position=_position(parser, d.position, w),
        x=_float(parser, 'hud', 'x', d.x, w, 0.0, 1.0),
        y=_float(parser, 'hud', 'y', d.y, w, 0.0, 1.0),
        show_hp=_bool(parser, 'hud', 'show_hp', d.show_hp, w),
        show_percentage=_bool(parser, 'hud', 'show_percentage', d.show_percentage, w),
        show_threshold_markers=_bool(parser, 'hud', 'show_threshold_markers', d.show_threshold_markers, w),
        trail_enabled=_bool(parser, 'damage_trail', 'enabled', d.trail_enabled, w),
        hold=_float(parser, 'damage_trail', 'hold_duration', d.hold, w, 0.0, 5.0),
        drain=_float(parser, 'damage_trail', 'drain_duration', d.drain, w, 0.0, 5.0),
        alert_enabled=_bool(parser, 'low_health_alert', 'enabled', d.alert_enabled, w),
        threshold=threshold, recovery=recovery, duration=duration,
        sound=_bool(parser, 'low_health_alert', 'sound', d.sound, w),
    )
    return cfg, w
