"""Print the recomputed max HP and its inputs once a second. Needs the game running. Read-only.

Derived from linygany1/korridor-helper / korribrr. Compare max_hp with the in-game max HP.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from huddidor import cache, il2cpp, maxhp  # noqa: E402
from huddidor.live import Live  # noqa: E402


def main():
    live = Live(cache.ensure())
    live.attach()
    index = il2cpp.build_index(extra=())[2]
    reader = maxhp.MaxHPReader(live.game, index)
    while True:
        state = live.read()
        game = live.game
        t = reader._bonuses((15, 39, 60)) or (None, None, None)
        settings = reader.settings
        base = [game.read_f32(settings + game.off('PlayerSettings', n)) if settings and game.off('PlayerSettings', n) is not None else None
                for n in ('baseHP', 'baseHPPerMark')]
        value = reader.read(state)
        print('hp=%s stage=%s marks=%s teeth=%s T15=%s T39=%s T60=%s baseHP=%s baseHPPerMark=%s giant=%s '
              'max_hp=%s err=%s' % (
                  state.get('hp'), state.get('stage'), state.get('marks'), state.get('teeth'),
                  t[0], t[1], t[2], base[0], base[1], reader.giant_bonus, value, reader.error))
        time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
