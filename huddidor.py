"""Huddidor: a player health HUD drawn over KORRIDOR. Read-only: it never modifies the game.

Usage:
    python huddidor.py

Start the game before or after; the script waits for it. Ctrl+C quits. Settings live in
huddidor.ini. Each (re)attach to the game builds a fresh live reader and max-HP reader, and the
IL2CPP method index is built on a background thread so the first frames are not delayed (until it
is ready the HUD falls back to the highest HP seen this run).

Derived in part from linygany1/korridor-helper (see README.md and NOTICE).
"""
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, 'huddidor.ini')
sys.path.insert(0, HERE)
from huddidor import cache as C  # noqa: E402
from huddidor.alert import LowHealthAlert, play_sound  # noqa: E402
from huddidor.config import Config, load_config  # noqa: E402
from huddidor.controller import HudController  # noqa: E402
from huddidor.live import Live  # noqa: E402
from huddidor.maxhp import MaxHPReader  # noqa: E402

POLL = 0.05
CACHE_RETRY = 5.0
ALIVE_CHECK = 1.0         # seconds between process-liveness probes
ATTACH_RETRY = 1.0        # seconds between attach attempts while the game is absent
CLEAR_DEBOUNCE = 0.5      # seconds the controller must keep asking before the warning is cleared
TRANSIENT_REASONS = ('run state not available',)


def _build_index():
    from huddidor import il2cpp
    return il2cpp.build_index(extra=())[2]


def _spawn(fn):
    threading.Thread(target=fn, name='huddidor-index', daemon=True).start()


class IndexBox:
    """Result slot for one background index build (one per attach, so late builds are ignored)."""

    def __init__(self):
        self.index = None
        self.error = None
        self.done = False


@dataclass
class Context:
    config: Config
    slots: Any
    overlay: Any
    controller: HudController
    live_factory: Callable = Live
    reader_factory: Callable = MaxHPReader
    index_builder: Callable = _build_index
    spawn: Callable = _spawn
    play_sound: Callable = play_sound
    out: Callable = print
    live: Any = None
    maxhp_reader: Any = None
    connected: bool = False
    index_box: Optional[IndexBox] = None
    last_hud: Any = None
    clear_since: Optional[float] = None
    clear_sent: bool = True
    fallback_reported: bool = False
    lost_reported: bool = False
    next_alive_check: float = 0.0
    next_attach: float = 0.0


def _start_index_build(ctx):
    box = IndexBox()
    ctx.index_box = box

    def job():
        try:
            box.index = ctx.index_builder()
        except Exception as error:
            box.error = str(error)
        box.done = True
    ctx.spawn(job)


def _drop_connection(ctx, error):
    was_connected = ctx.connected
    if was_connected:
        ctx.out('lost connection: %s' % error)
    live = ctx.live
    ctx.live = ctx.maxhp_reader = ctx.index_box = None
    ctx.connected = False
    if live is not None:
        try:
            if live.game is not None:
                live.game.close()
        except Exception:
            pass
    if not was_connected:
        return                  # still waiting for the game: nothing was shown, don't spam the overlay
    ctx.overlay.publish(ctx.controller.disconnect())
    ctx.last_hud = None
    ctx.overlay.clear_alert()
    ctx.clear_since = None
    ctx.clear_sent = True


def _read_max_hp(ctx, state):
    box = ctx.index_box
    reader = ctx.maxhp_reader
    if box is None or reader is None or not box.done:
        return None
    if box.error is not None:
        if not ctx.fallback_reported:
            ctx.out('max HP unavailable (%s); using the highest HP seen this run' % box.error)
            ctx.fallback_reported = True
        return None
    reader.code_index = box.index
    value = reader.read(state)
    if value is None and reader.error and reader.error not in TRANSIENT_REASONS \
            and not ctx.fallback_reported:
        ctx.out('max HP unavailable (%s); using the highest HP seen this run' % reader.error)
        ctx.fallback_reported = True
    return value


def _blank(state):
    return (not state.get('in_level') and state.get('hp') is None and state.get('stage') is None
            and state.get('teeth') is None)


def _check_alive(ctx, state, now):
    """Memory reads never raise when the game exits, so probe the process explicitly."""
    if not _blank(state) and now < ctx.next_alive_check:
        return
    ctx.next_alive_check = now + ALIVE_CHECK
    if not ctx.live.game.alive():
        raise OSError('KORRIDOR.exe exited')


def poll_once(ctx, now):
    """One poll: read the game, update the HUD, fire/clear the warning."""
    if ctx.live is None and now < ctx.next_attach:
        return                                # game absent: a process snapshot at most once a second
    try:
        if ctx.live is None:
            ctx.live = ctx.live_factory(ctx.slots)
        state = ctx.live.read()
        _check_alive(ctx, state, now)
        if not ctx.connected:
            ctx.out('connected to KORRIDOR')
            ctx.connected = True
            ctx.fallback_reported = False
            ctx.maxhp_reader = ctx.reader_factory(ctx.live.game)
            _start_index_build(ctx)
    except Exception as error:               # game closed / not started yet
        if not ctx.connected:
            ctx.next_attach = now + ATTACH_RETRY  # a lost connection retries once right away
        _drop_connection(ctx, error)
        return
    max_hp = _read_max_hp(ctx, state)
    hud, fire = ctx.controller.update(state, max_hp)
    if hud != ctx.last_hud:
        ctx.overlay.publish(hud)
        ctx.last_hud = hud
    if fire:
        ctx.out('low health: %d / %d HP' % (hud.hp, hud.max_hp))
        if ctx.config.sound:
            ctx.play_sound()
        ctx.overlay.alert()
        ctx.clear_since = None
        ctx.clear_sent = False
    elif ctx.controller.clear_warning:
        if ctx.clear_since is None:
            ctx.clear_since = now
        elif now - ctx.clear_since >= CLEAR_DEBOUNCE and not ctx.clear_sent:
            ctx.overlay.clear_alert()
            ctx.clear_sent = True
    else:
        ctx.clear_since = None


def _safe_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass


def main(argv, config_path=CONFIG, out=print):
    _safe_console()
    config, warnings = load_config(config_path)
    for line in warnings:
        out('config: %s' % line)
    if not config.hud_enabled:
        out('HUD disabled in huddidor.ini ([hud] enabled = false); nothing to do.')
        return 0

    from huddidor.overlay import Overlay
    out('Huddidor: health HUD for KORRIDOR (read-only, Ctrl+C quits)')
    if config.alert_enabled:
        out('low health alert: below %g%% (rearms at %g%%), %gs%s' % (
            config.threshold * 100, config.recovery * 100, config.duration,
            '' if config.sound else ', silent'))
    out('waiting for KORRIDOR...')

    overlay = Overlay(config)
    alert = LowHealthAlert(config.threshold, config.recovery) if config.alert_enabled else None
    overlay.start()
    ctx = None
    slots = None
    next_cache_time = 0.0
    cache_error = None
    try:
        while True:
            if slots is None:
                if time.monotonic() >= next_cache_time:
                    try:
                        slots = C.ensure()
                        out('game data ready')
                        ctx = Context(config=config, slots=slots, overlay=overlay,
                                      controller=HudController(alert), out=out)
                    except Exception as error:
                        if str(error) != cache_error:
                            out('game data not ready: %s' % error)
                            cache_error = str(error)
                        next_cache_time = time.monotonic() + CACHE_RETRY
                if slots is None:
                    time.sleep(POLL)
                    continue
            poll_once(ctx, time.monotonic())
            time.sleep(POLL)
    except KeyboardInterrupt:
        out('stopping...')
    finally:
        overlay.stop()
        if ctx is not None and ctx.live is not None and ctx.live.game is not None:
            try:
                ctx.live.game.close()
            except Exception:
                pass
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
