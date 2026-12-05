"""Unit tests for Live.read() using a fake Game."""
import unittest

from huddidor.live import Live

SAVE, GS, MM = 0x200, 0x300, 0x500


class FakeGame:
    def __init__(self, statics=None, ptrs=None, nums=None, u64=None, klasses=None):
        self.statics = statics or {}
        self.ptrs = ptrs or {}
        self.nums = nums or {}
        self.u64 = u64 or {}
        self.klasses = dict(klasses or {})
        self.learned = []

    def static(self, cls, field):
        return self.statics.get((cls, field), 0)

    def ptr(self, obj, cls, field):
        return self.ptrs.get((obj, cls, field), 0)

    def num(self, obj, cls, field, kind='i'):
        return self.nums.get((obj, cls, field, kind), self.nums.get((obj, cls, field)))

    def read_u64(self, address):
        return self.u64.get(address, 0)

    def learn(self, obj):
        self.learned.append(obj)
        return 'Learned'

    def klass(self, name):
        return self.klasses.get(name)

    def find_klasses(self):
        return self.klasses


def make_live(game):
    live = Live.__new__(Live)
    live.slots_cache = None
    live.game = game
    live.last_scan = 0
    return live


class LiveReadTests(unittest.TestCase):
    def live_with(self, nums=None, with_save=True):
        statics = {('Data', 'saveFile'): 0x100} if with_save else {}
        u64 = {0x100: SAVE} if with_save else {}
        ptrs = {(SAVE, 'SaveFile', 'currentGameSave'): GS} if with_save else {}
        return make_live(FakeGame(statics=statics, u64=u64, ptrs=ptrs, nums=nums))

    def test_full_state(self):
        game = FakeGame(
            statics={('Data', 'saveFile'): 0x100, ('MainManager', 'I'): 0x400},
            u64={0x100: 0x200, 0x400: 0x500, 0x510: 1},
            ptrs={(0x200, 'SaveFile', 'currentGameSave'): 0x300,
                  (0x500, 'MainManager', 'currentBoss'): 0},
            nums={(0x300, 'GameSave', 'started', 'b'): 1,
                  (0x300, 'GameSave', 'hp', 'f'): 42.5,
                  (0x300, 'GameSave', 'currentStage'): 2,
                  (0x500, 'MainManager', 'gameState'): 0},
            klasses={'MainManager': 0x999},
        )
        state = make_live(game).read()
        self.assertTrue(state['in_level'])
        self.assertTrue(state['started'])
        self.assertEqual(state['state'], 'play')
        self.assertAlmostEqual(state['hp'], 42.5)
        self.assertEqual(state['stage'], 2)
        self.assertFalse(state['boss'])
        self.assertNotIn('segment', state)

    def test_boss_present(self):
        game = FakeGame(
            statics={('MainManager', 'I'): 0x400},
            u64={0x400: 0x500, 0x510: 1},
            ptrs={(0x500, 'MainManager', 'currentBoss'): 0x600},
            nums={(0x500, 'MainManager', 'gameState'): 1},
            klasses={'MainManager': 0x999},
        )
        state = make_live(game).read()
        self.assertTrue(state['boss'])
        self.assertEqual(state['state'], 'boss')

    def test_no_save_file(self):
        game = FakeGame(statics={('Data', 'saveFile'): 0})
        state = make_live(game).read()
        self.assertFalse(state['started'])
        self.assertIsNone(state['hp'])
        self.assertIsNone(state['stage'])
        self.assertIsNone(state['marks'])
        self.assertIsNone(state['teeth'])
        self.assertFalse(state['in_level'])
        self.assertIsNone(state['state'])
        self.assertFalse(state['boss'])

    def test_reads_marks_and_teeth(self):
        state = self.live_with(nums={(SAVE, 'SaveFile', 'teeth'): 3,
                                     (GS, 'GameSave', 'marks'): 12}).read()
        self.assertEqual((state['marks'], state['teeth']), (12, 3))

    def test_no_save_gives_unavailable_hp(self):
        self.assertIsNone(self.live_with(with_save=False).read()['hp'])

    def test_unreadable_hp_is_none_not_zero(self):
        self.assertIsNone(self.live_with().read()['hp'])


if __name__ == '__main__':
    unittest.main()
