"""Damage trail animation: a lagging bar that holds, then drains to the current fraction.

Pure logic. Time is always supplied by the caller as monotonic seconds.
"""
from typing import Optional


class DamageTrail:
    def __init__(self, hold: float = 0.25, drain: float = 0.6) -> None:
        self.hold = hold
        self.drain = drain
        self.reset()

    def reset(self, fraction: Optional[float] = None) -> None:
        self._start = fraction
        self._hold_start = 0.0
        self._last = fraction
        self._paused_at: Optional[float] = None
        self._frozen: Optional[float] = None
        self._pending_sync = False

    @property
    def value(self) -> Optional[float]:
        return self._frozen if self._paused_at is not None else self._start

    def _displayed(self, now: float, fraction: float) -> float:
        start = self._start
        elapsed = now - self._hold_start
        if elapsed < self.hold:
            shown = start
        elif self.drain <= 0:
            shown = fraction
        else:
            p = (elapsed - self.hold) / self.drain
            if p >= 1.0 - 1e-9:
                p = 1.0
            shown = start + (fraction - start) * p
        return max(shown, fraction)

    def _snap(self, fraction: float, now: float) -> float:
        self._start = fraction
        self._hold_start = now
        self._last = fraction
        return fraction

    def update(self, fraction: float, now: float, running: bool = True,
               max_changed: bool = False) -> float:
        if not running:
            if self._paused_at is None:
                self._frozen = fraction if self._start is None else self._displayed(now, fraction)
                self._paused_at = now
                self._pending_sync = max_changed
            else:
                if max_changed:
                    self._pending_sync = True
                if fraction < self._last and not self._pending_sync:
                    # damage while paused: restart the hold from the frozen value on resume
                    self._start = self._frozen
                    self._hold_start = now
                    self._paused_at = now
            self._last = fraction
            if self._pending_sync:
                self._frozen = fraction
            self._frozen = max(self._frozen, fraction)
            return self._frozen
        sync = max_changed or self._pending_sync
        self._pending_sync = False
        if self._paused_at is not None:
            self._hold_start += now - self._paused_at
            self._paused_at = None
            self._frozen = None
        if self._start is None or sync:
            return self._snap(fraction, now)
        shown = self._displayed(now, self._last)
        if fraction >= shown:
            return self._snap(fraction, now)
        if fraction < self._last:
            self._start = shown
            self._hold_start = now
        self._last = fraction
        return self._displayed(now, fraction)
