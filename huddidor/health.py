"""Pure health math, state classification and text formatting for the HUD."""
import math

NORMAL, DANGER, CRITICAL = 'normal', 'danger', 'critical'
DANGER_AT = 0.5
CRITICAL_AT = 0.2

VISIBLE_STATES = ('play', 'boss', 'pause', 'choosePermanentRune', 'cinematic')
COMBAT_STATES = ('play', 'boss')

_HP_LIMIT = 1e6


def _finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def valid_hp(value):
    """True for a finite number in the range 0..1e6."""
    return _finite_number(value) and 0 <= value <= _HP_LIMIT


def _valid_max(value):
    # max_hp is capped at 1e6 like hp (a sanity bound, not a game rule).
    return _finite_number(value) and 0 < value <= _HP_LIMIT


def display_max(hp, max_hp):
    """Max HP to show: never below current HP; None when either input is unusable."""
    if not valid_hp(hp) or not _valid_max(max_hp):
        return None
    result = max(max_hp, hp)
    return result if result > 0 else None


def health_fraction(hp, max_hp):
    """Fraction of health in 0..1, or None when unavailable."""
    top = display_max(hp, max_hp)
    if top is None:
        return None
    return min(1.0, max(0.0, hp / top))


def health_state(fraction):
    if fraction >= DANGER_AT:
        return NORMAL
    if fraction >= CRITICAL_AT:
        return DANGER
    return CRITICAL


def format_health(hp, max_hp, show_hp=True, show_percentage=True):
    """Text like '630 / 900 (70%)'; empty when unavailable or nothing is enabled."""
    fraction = health_fraction(hp, max_hp)
    if fraction is None:
        return ''
    top = display_max(hp, max_hp)
    shown_hp = math.ceil(hp)
    shown_max = max(round(top), shown_hp, 1)
    parts = []
    if show_hp:
        parts.append('%d / %d' % (shown_hp, shown_max))
    if show_percentage:
        # From the displayed integers so text and percentage agree (900 / 900 is 100%), but
        # clamped by the real fraction so 50% always means Normal and 20% never shows in Critical.
        pct = shown_hp * 100 // shown_max
        if fraction < CRITICAL_AT:
            pct = min(pct, 19)
        elif fraction < DANGER_AT:
            pct = min(pct, 49)
        text = '%d%%' % pct
        parts.append('(%s)' % text if show_hp else text)
    return ' '.join(parts)


def hud_visible(state):
    hp = state.get('hp')
    return bool(state.get('in_level') and state.get('started')
                and state.get('state') in VISIBLE_STATES
                and valid_hp(hp) and hp > 0)


def in_combat(state):
    return hud_visible(state) and state['state'] in COMBAT_STATES
