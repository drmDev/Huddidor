"""HUD controller: turns raw game state into what the overlay should show, and when to warn.

Derived from the korribrr mod's run tracking (same author's project). Pure logic, no drawing
and no memory access: feed it the state dict from live.py and the player's max HP.
"""
from dataclasses import dataclass

from . import health


@dataclass(frozen=True)
class HudState:
    visible: bool = False
    combat: bool = False
    hp: float = 0.0
    max_hp: float = 0.0
    run_id: int = 0


HIDDEN = HudState()


class HudController:
    def __init__(self, alert=None):
        self.alert = alert
        self.run_id = 0
        self._started = False
        self._stage = None
        self._peak = 0.0
        self._clear = False

    @property
    def clear_warning(self):
        """True when a visible warning should be cancelled (run ended, death, HUD hidden)."""
        return self._clear

    def _new_run(self):
        self.run_id += 1
        self._peak = 0.0
        if self.alert is not None:
            self.alert.reset()

    def _track_run(self, state):
        started = bool(state.get('started'))
        stage = state.get('stage')
        stage = stage if isinstance(stage, int) and not isinstance(stage, bool) else None
        decreased = stage is not None and self._stage is not None and stage < self._stage
        if (started and not self._started) or decreased:
            self._new_run()
        self._started = started
        if stage is not None:
            self._stage = stage

    def update(self, state, max_hp):
        """Return (HudState, fire_warning_now)."""
        if state is None:
            self._clear = True
            return HIDDEN, False
        self._track_run(state)
        hp = state.get('hp')
        if state.get('started') and health.valid_hp(hp) and hp > 0:
            self._peak = max(self._peak, hp)
        top = health.display_max(hp, max_hp)
        if top is None:
            top = health.display_max(hp, self._peak)
        fraction = health.health_fraction(hp, top) if top is not None else None
        visible = health.hud_visible(state) and fraction is not None
        self._clear = not visible
        if not visible:
            return HudState(run_id=self.run_id), False
        combat = health.in_combat(state)
        fire = False
        if self.alert is not None:
            fire = bool(self.alert.update(fraction, combat))
        return HudState(True, combat, float(hp), float(top), self.run_id), fire

    def disconnect(self):
        """Game connection lost: forget the run and hide."""
        self._started = False
        self._stage = None
        self._peak = 0.0
        self._clear = True
        if self.alert is not None:
            self.alert.reset()
        return HIDDEN
