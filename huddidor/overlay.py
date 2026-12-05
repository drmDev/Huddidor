"""Health HUD overlay: two click-through layered windows (the frame and the MOVE! warning).

OverlayModel holds the per-tick decisions (visibility, damage trail, warning opacity) with no
Win32 calls, so it is unit tested directly. Overlay runs it on a daemon thread that owns both
windows: every window is created, updated and destroyed on that thread, while publish(), alert()
and clear_alert() only queue data under a lock. Pixels come from Pillow (compose.py) and reach the
screen through UpdateLayeredWindow, so the soft glows blend per pixel with the game.

Derived from the korribrr mod's overlay.py (same author's project): game window lookup, DPI
awareness and the thread structure. The game window must be titled KORRIDOR and belong to
KORRIDOR.exe (GameWindow). Nothing here touches game memory.

Run the self-test (fake damage sequence over the screen for 8 seconds):
    python -m huddidor.overlay
"""
import ctypes
import ctypes.wintypes as wt
import sys
import threading
import time
from typing import NamedTuple, Optional, Tuple

from huddidor import compose, health, layout, winproc
from huddidor.alert import alert_alpha
from huddidor.config import Config
from huddidor.controller import HIDDEN, HudState
from huddidor.layered import LayeredWindow, is_window, pump
from huddidor.trail import DamageTrail

TICK_MS = 33
MAX_EPSILON = 0.5        # a max HP change larger than this re-syncs the damage trail

_user32 = ctypes.WinDLL('user32')
_user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
_user32.FindWindowExW.restype = wt.HWND
_user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_user32.GetWindowThreadProcessId.restype = wt.DWORD
_user32.IsWindow.argtypes = [wt.HWND]
_user32.IsWindow.restype = wt.BOOL
_user32.IsIconic.argtypes = [wt.HWND]
_user32.IsIconic.restype = wt.BOOL
_user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
_user32.GetClientRect.restype = wt.BOOL
_user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
_user32.ClientToScreen.restype = wt.BOOL
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wt.HWND
_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.GetSystemMetrics.restype = ctypes.c_int


def _set_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)      # per-monitor
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _windows_titled(title):
    """Every top-level window whose title is exactly `title`, in z-order."""
    result, hwnd = [], None
    for _ in range(64):                      # bound the walk; a handful of matches at most
        hwnd = _user32.FindWindowExW(None, hwnd, None, title)
        if not hwnd:
            break
        result.append(hwnd)
    return result


def _window_exe(hwnd):
    pid = wt.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return winproc.pid_exe_name(pid.value)


class GameWindow:
    """The game's top-level window: titled KORRIDOR *and* owned by KORRIDOR.exe.

    A title match alone could be an Explorer window open on a folder named KORRIDOR. The validated
    hwnd is cached; it is checked with IsWindow on every call and fully looked up again at most
    once per `recheck` seconds (also while the game is absent). Lookups are injectable for tests.
    """

    def __init__(self, title='KORRIDOR', exe='KORRIDOR.exe', find_all=None, owner_exe=None,
                 is_window=None, clock=None, recheck=1.0):
        self.title = title
        self.exe = exe.lower()
        self._find_all = find_all or _windows_titled
        self._owner_exe = owner_exe or _window_exe
        self._is_window = is_window or (lambda hwnd: bool(_user32.IsWindow(hwnd)))
        self._clock = clock or time.monotonic
        self._recheck = recheck
        self._hwnd = None
        self._next_check = None

    def hwnd(self):
        now = self._clock()
        due = self._next_check is None or now >= self._next_check
        if self._hwnd and not due:
            if self._is_window(self._hwnd):
                return self._hwnd
        elif not due:
            return None                          # game absent: wait for the next recheck
        self._next_check = now + self._recheck
        self._hwnd = next((hwnd for hwnd in self._find_all(self.title)
                           if (self._owner_exe(hwnd) or '').lower() == self.exe), None)
        return self._hwnd


_GAME_WINDOW = None


def _default_window():
    global _GAME_WINDOW
    if _GAME_WINDOW is None:
        _GAME_WINDOW = GameWindow()
    return _GAME_WINDOW


def client_rect(hwnd):
    """Client area of a window in screen pixels: (x, y, w, h), or None when minimised/gone."""
    if not hwnd or _user32.IsIconic(hwnd):
        return None
    r = wt.RECT()
    if not _user32.GetClientRect(hwnd, ctypes.byref(r)):
        return None
    pt = wt.POINT(0, 0)
    _user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


def game_rect(window=None):
    """Client area of the validated game window in screen pixels: (x, y, w, h) or None."""
    hwnd = (window or _default_window()).hwnd()
    return client_rect(hwnd) if hwnd else None


def game_is_foreground(window=None):
    hwnd = (window or _default_window()).hwnd()
    return bool(hwnd) and _user32.GetForegroundWindow() == hwnd


def screen_rect():
    """The primary monitor as a stand-in client rect (self-test without the game)."""
    return 0, 0, _user32.GetSystemMetrics(0), _user32.GetSystemMetrics(1)


class Frame(NamedTuple):
    hud_visible: bool
    frame_rect: Optional[Tuple[int, int, int, int]]
    fraction: float
    trail: float
    text: str
    health_state: str
    warning_alpha: float


class OverlayModel:
    """Per-tick overlay decisions. Time (`now`) is monotonic seconds supplied by the caller."""

    def __init__(self, config, require_focus=True):
        self.config = config
        self.require_focus = require_focus
        self.trail = DamageTrail(config.hold, config.drain)
        self._run_id = None
        self._max_hp = None
        self._warning_started = None

    def _commands(self, commands, now):
        for command in commands:
            if command[0] == 'start':
                self._warning_started = now
            elif command[0] == 'clear':
                self._warning_started = None

    def _warning(self, state, frame, focused, now):
        if self._warning_started is None:
            return 0.0
        duration = self.config.duration
        elapsed = now - self._warning_started
        if elapsed >= duration:
            self._warning_started = None
            return 0.0
        if not (state.visible and state.combat and frame is not None and focused):
            return 0.0              # hidden while paused or unfocused; the real-time clock keeps running
        return alert_alpha(elapsed, duration)

    def _trail(self, state, fraction, now):
        if self._run_id is not None and state.run_id != self._run_id:
            self.trail.reset(fraction)
            self._max_hp = None
        max_changed = self._max_hp is not None and abs(state.max_hp - self._max_hp) > MAX_EPSILON
        self._run_id = state.run_id
        self._max_hp = state.max_hp
        value = self.trail.update(fraction, now, running=state.combat, max_changed=max_changed)
        return value if self.config.trail_enabled else fraction

    def _frame_rect(self, rect):
        if not rect:
            return None
        cfg = self.config
        px, py = layout.preset_xy(cfg.position, rect, cfg.scale)
        return layout.frame_rect(rect, cfg.scale, px if cfg.x is None else cfg.x,
                                 py if cfg.y is None else cfg.y)

    def tick(self, state, rect, focused, now, commands):
        self._commands(commands, now)
        cfg = self.config
        focused = bool(focused) or not self.require_focus
        frame = self._frame_rect(rect)
        fraction = health.health_fraction(state.hp, state.max_hp) if state.visible else None
        warning = self._warning(state, frame, focused, now)
        if fraction is None:
            return Frame(False, frame, 0.0, 0.0, '', health.NORMAL, warning)
        trail = self._trail(state, fraction, now)
        text = health.format_health(state.hp, state.max_hp, cfg.show_hp, cfg.show_percentage)
        shown = bool(cfg.hud_enabled and frame is not None and focused)
        return Frame(shown, frame, fraction, trail, text, health.health_state(fraction), warning)


class Overlay:
    def __init__(self, config: Config, require_game=True, require_focus=True):
        self.config = config
        self._require_game = require_game
        self._require_focus = require_focus
        self._lock = threading.Lock()
        self._latest = HIDDEN
        self._commands = []
        self._stop = threading.Event()
        self._thread = None
        self._model = OverlayModel(config, require_focus)
        self._game_window = GameWindow()
        self._layers = None
        self._hud = None
        self._warning = None
        self._hud_key = None
        self._hud_data = None
        self._hud_size = None
        self._hud_pos = None
        self._warn_key = None
        self._warn_image = None
        self._errors = set()
        self.stats = dict(ticks=0, hud_uploads=0, hud_moves=0, warning_renders=0, warning_frames=0)
        self.hwnds = ()

    # ------------------------------------------------------------------ public
    def start(self):
        self._thread = threading.Thread(target=self._run, name='huddidor-overlay', daemon=True)
        self._thread.start()

    def publish(self, state: HudState):
        with self._lock:
            self._latest = state

    def alert(self):
        """Start (or restart) the MOVE! warning."""
        with self._lock:
            self._commands.append(('start',))

    def clear_alert(self):
        """Remove any visible warning right away."""
        with self._lock:
            self._commands.append(('clear',))

    def stop(self):
        """Ask the overlay thread to finish; it destroys both windows itself. Joins up to 5 s."""
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=5.0)

    # ------------------------------------------------------------------ thread
    def _report(self, where, error):
        key = (where, str(error))
        if key not in self._errors:
            self._errors.add(key)
            print('overlay %s error: %s' % (where, error), flush=True)

    def _run(self):
        try:
            _set_dpi_awareness()
            self._layers = compose.HudLayers()
            self._hud = LayeredWindow('hud')
            self._warning = LayeredWindow('warning')
            if not self._layers.ok:
                print('hud window disabled: %s' % self._layers.error, flush=True)
                self._hud.failed = True
            else:
                self._hud.create()
            self._warning.create()
            self.hwnds = (self._hud.hwnd, self._warning.hwnd)
            while not self._stop.is_set():
                began = time.monotonic()
                try:
                    self._step()
                except Exception as error:
                    self._report('tick', error)
                self._stop.wait(max(0.005, TICK_MS / 1000.0 - (time.monotonic() - began)))
        except Exception as error:
            print('overlay disabled: %s' % error, flush=True)
        finally:
            for window in (self._hud, self._warning):
                if window is not None:
                    try:
                        window.destroy()
                    except Exception:
                        pass
            try:
                pump()
            except Exception:
                pass

    def _step(self):
        pump()
        with self._lock:
            state = self._latest
            commands, self._commands = self._commands, []
        hwnd = self._game_window.hwnd()
        rect = client_rect(hwnd) if hwnd else None
        focused = rect is not None and _user32.GetForegroundWindow() == hwnd
        if rect is None and not self._require_game:
            rect = screen_rect()
        frame = self._model.tick(state, rect, focused, time.monotonic(), commands)
        self.stats['ticks'] += 1
        self._draw_hud(frame)
        self._draw_warning(frame, rect)

    def _draw_hud(self, frame):
        window = self._hud
        if window is None or window.failed:
            return
        if not frame.hud_visible:
            window.hide()
            return
        try:
            x, y, w, h = frame.frame_rect
            sized = self._layers.sized(w, h)
            x0, _, x1, _ = sized.inner
            iw = x1 - x0
            markers = self.config.show_threshold_markers
            key = ((w, h), round(iw * frame.fraction), round(iw * frame.trail), frame.text,
                   frame.health_state, markers)
            if key != self._hud_key:
                image = compose.compose_hud(sized, frame.fraction, frame.trail, frame.text,
                                            frame.health_state, markers)
                self._hud_data = compose.to_bgra_premultiplied(image)
                self._hud_size = image.size
                self._hud_key = key
                self.stats['hud_uploads'] += 1
                window.update(self._hud_data, self._hud_size, (x, y))
            elif not window.visible:
                window.update(self._hud_data, self._hud_size, (x, y))
            elif (x, y) != self._hud_pos:
                if window.move((x, y)):
                    self.stats['hud_moves'] += 1
            self._hud_pos = (x, y)
        except Exception as error:
            self._disable(window, error)

    def _draw_warning(self, frame, rect):
        window = self._warning
        if window is None or window.failed:
            return
        if frame.warning_alpha <= 0 or frame.frame_rect is None or rect is None:
            window.hide()
            return
        try:
            client_h = rect[3]
            if client_h != self._warn_key:
                w, h, margin_y, image = compose.render_warning(client_h, compose.FONT_PATH,
                                                               compose.GLOW_PATH)
                self._warn_image = (w, h, margin_y, compose.to_bgra_premultiplied(image))
                self._warn_key = client_h
                self.stats['warning_renders'] += 1
            w, h, margin_y, data = self._warn_image
            pos = layout.warning_position(frame.frame_rect, w, h, rect, margin_y)
            if window.update(data, (w, h), pos, frame.warning_alpha):
                self.stats['warning_frames'] += 1
        except Exception as error:
            self._disable(window, error)

    def _disable(self, window, error):
        print('%s window disabled: %s' % (window.name, error), flush=True)
        window.failed = True
        try:
            window.hide()
        except Exception:
            pass


def _self_test(seconds=8.0):
    """Fake damage sequence over the primary screen: 900 -> 630 -> 400 (+warning) -> 150 -> 700."""
    overlay = Overlay(Config(), require_game=False, require_focus=False)
    overlay.start()
    script = [(0.0, 900.0, False), (1.0, 630.0, False), (2.5, 400.0, True), (4.0, 150.0, False),
              (5.5, 700.0, False)]
    print('overlay self-test: %.0f s over %r (game rect %r)' % (seconds, screen_rect(), game_rect()),
          flush=True)
    start = time.monotonic()
    for at, hp, warn in script:
        if at >= seconds:
            break
        delay = start + at - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        overlay.publish(HudState(True, True, hp, 900.0, 1))
        if warn:
            overlay.alert()
        print('  t=%.1f hp=%g%s' % (time.monotonic() - start, hp, ' + MOVE!' if warn else ''), flush=True)
    remaining = start + seconds - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)
    hwnds = overlay.hwnds
    overlay.stop()
    alive = overlay._thread.is_alive()
    leaked = [h for h in hwnds if is_window(h)]
    print('overlay self-test: stopped (thread alive=%s, windows created=%d, still existing=%d, stats=%r)'
          % (alive, sum(1 for h in hwnds if h), len(leaked), overlay.stats), flush=True)


if __name__ == '__main__':
    _self_test(float(sys.argv[1]) if len(sys.argv) > 1 else 8.0)
