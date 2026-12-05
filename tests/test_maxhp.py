"""Unit tests for the max HP formula and MaxHPReader using a fake Game."""
import os
import re
import struct
import unittest

from huddidor import maxhp
from huddidor.maxhp import MaxHPReader, compute_max_hp, settings_pointer

SETTINGS, LIST, ITEMS, STATIC_ADDR = 0x1000, 0x2000, 0x3000, 0x4000
MERC_STATIC, MERC_LIST = 0x5000, 0x6000
EFFECT_OFF, POWER_OFF = 0x68, 0x6c
GIANT, HOLY = 2, 1


class FakeGame:
    delta = 0

    def __init__(self, base_hp=600, per_mark=10, bonuses=None, size=64, settings_fields=True, static=True,
                 mercenaries=None, merc_class='FX_MercenaryEffect', merc_fields=True):
        """mercenaries: list of (effect, power) for Player.mercenaryEffects, or None for no list."""
        self.mem = {}
        self.i32_extra = {}
        self.f32 = {SETTINGS + 0x20: base_hp, SETTINGS + 0x24: per_mark}
        self.merc_class = merc_class
        self.merc_fields = merc_fields
        self.list_reads = 0
        self.set_mercenaries(mercenaries)
        self.settings_fields = settings_fields
        self.static_ok = static
        self.size = size
        self.mem[STATIC_ADDR] = LIST
        self.mem[LIST + 0x10] = ITEMS
        self.i32 = {LIST + 0x18: size}
        for index, value in (bonuses or {}).items():
            self.f32[ITEMS + 0x20 + 4 * index] = value
        self.u64_reads = 0

    def set_mercenaries(self, mercenaries):
        self.mercenaries = mercenaries
        self.objects = [0x7000 + 0x100 * index for index in range(len(mercenaries or ()))]
        for obj, (effect, power) in zip(self.objects, mercenaries or ()):
            self.i32_extra[obj + EFFECT_OFF] = effect
            self.f32[obj + POWER_OFF] = power
        self.mem[MERC_STATIC] = MERC_LIST if mercenaries is not None else 0

    i32_extra = None

    def off(self, cls, name):
        if cls == self.merc_class:
            return {'effect': EFFECT_OFF, 'power': POWER_OFF}.get(name) if self.merc_fields else None
        if cls != 'PlayerSettings' or not self.settings_fields:
            return None
        return {'baseHP': 0x20, 'baseHPPerMark': 0x24}.get(name)

    def static(self, cls, field):
        if field == 'mercenaryEffects':
            return MERC_STATIC
        return STATIC_ADDR if self.static_ok else 0

    def read_list_ptrs(self, address):
        self.list_reads += 1
        return list(self.objects) if address == MERC_LIST else []

    def learn(self, obj):
        return self.merc_class if obj in self.objects else None

    def read_u64(self, address):
        self.u64_reads += 1
        return self.mem.get(address, 0)

    def read_i32(self, address):
        if address == MERC_LIST + 0x18:
            return len(self.objects)
        return self.i32.get(address, self.i32_extra.get(address, 0))

    def read_f32(self, address):
        return self.f32.get(address, 0.0)


def reader_with(pointer=SETTINGS, clock=None, **kwargs):
    return MaxHPReader(FakeGame(**kwargs), code_index={}, pointer_finder=lambda *a: pointer, clock=clock)


STATE = dict(stage=2, marks=5, teeth=3)


class FormulaTests(unittest.TestCase):
    def test_stock_start_is_600(self):
        self.assertEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, 0), 600)

    def test_marks_teeth_and_stage_bonus(self):
        self.assertEqual(compute_max_hp(600, 10, 2, 5, 3, 20, 0, 0), 740)

    def test_hp_per_mark_floor_is_one(self):
        self.assertEqual(compute_max_hp(600, 10, 0, 4, 0, 0, -50, 0), 604)

    def test_health_multiplier(self):
        self.assertAlmostEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, 50), 900)

    def test_multiplier_floor(self):
        # Player.MaxHP: a multiplier <= 0 becomes 1e-5, and the result is clamped to at least 1.
        self.assertAlmostEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, -200), 1.0)
        self.assertAlmostEqual(compute_max_hp(600000, 10, 0, 0, 0, 0, 0, -200), 600000 * 1e-5)

    def test_hp_per_mark_is_floored(self):
        # HPPerMark() = FloorToInt(max(1, baseHPPerMark + T(hpPerMark))) (roundsd mode 9 = floor).
        self.assertEqual(compute_max_hp(600, 10, 0, 4, 0, 0, 2.9, 0), 600 + 12 * 4)
        self.assertEqual(compute_max_hp(600, 10, 0, 4, 0, 0, 2.5, 0), 600 + 12 * 4)
        self.assertEqual(compute_max_hp(600, 10, 0, 4, 0, 0, -9.5, 0), 600 + 1 * 4)

    def test_flat_bonus_added_after_multiplier(self):
        self.assertAlmostEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, 50, flat_bonus=100), 600 * 1.5 + 100)


class ReaderTests(unittest.TestCase):
    def test_reader_reads_fake_memory(self):
        self.assertEqual(reader_with(bonuses={15: 20}).read(STATE), 740)

    def test_reader_uses_all_three_bonuses(self):
        value = reader_with(bonuses={15: 20, 39: 50, 60: 5}).read(STATE)
        self.assertAlmostEqual(value, (600 + 20 * 3 + 15 * 5 + 30) * 1.5)

    def test_reader_returns_none_when_settings_missing(self):
        reader = reader_with(pointer=None)
        self.assertIsNone(reader.read(STATE))
        self.assertTrue(reader.error)

    def test_reader_returns_none_when_field_offsets_missing(self):
        reader = reader_with(settings_fields=False)
        self.assertIsNone(reader.read(STATE))
        self.assertTrue(reader.error)

    def test_reader_returns_none_when_bonus_list_missing(self):
        reader = reader_with(static=False)
        self.assertIsNone(reader.read(STATE))
        self.assertTrue(reader.error)

    def test_reader_returns_none_when_bonus_index_beyond_size(self):
        reader = reader_with(size=16, bonuses={15: 20})
        self.assertIsNone(reader.read(STATE))
        self.assertTrue(reader.error)

    def test_reader_returns_none_without_stage_marks_teeth(self):
        self.assertIsNone(reader_with().read(dict(stage=None, marks=1, teeth=0)))

    def test_reader_rejects_insane_values(self):
        reader = reader_with(base_hp=1e30)
        self.assertIsNone(reader.read(STATE))
        self.assertTrue(reader.error)

    def test_reader_rejects_nan(self):
        self.assertIsNone(reader_with(base_hp=float('nan')).read(STATE))

    def test_pointer_resolved_once(self):
        calls = []
        reader = MaxHPReader(FakeGame(), code_index={}, pointer_finder=lambda *a: calls.append(1) or SETTINGS)
        reader.read(STATE)
        reader.read(STATE)
        self.assertEqual(len(calls), 1)

    def test_pointer_retry_throttled_to_two_seconds(self):
        calls, now = [], [100.0]
        reader = MaxHPReader(FakeGame(), code_index={}, pointer_finder=lambda *a: calls.append(1),
                             clock=lambda: now[0])
        reader.read(STATE)
        now[0] += 1.0
        reader.read(STATE)
        self.assertEqual(len(calls), 1)
        now[0] += 1.5
        reader.read(STATE)
        self.assertEqual(len(calls), 2)


class MercenaryTests(unittest.TestCase):
    def test_giant_power_added_flat_after_multiplier(self):
        value = reader_with(bonuses={39: 50}, mercenaries=[(GIANT, 150.0)]).read(STATE)
        self.assertAlmostEqual(value, (600 + 50 + 30) * 1.5 + 150)

    def test_several_giants_add_up_and_others_are_ignored(self):
        value = reader_with(mercenaries=[(GIANT, 100.0), (HOLY, 999.0), (GIANT, 50.0)]).read(STATE)
        self.assertAlmostEqual(value, 600 + 50 + 30 + 150)

    def test_missing_list_contributes_zero(self):
        reader = reader_with(mercenaries=None)
        self.assertEqual(reader.read(STATE), 680)
        self.assertIsNone(reader.error)

    def test_missing_element_fields_contribute_zero(self):
        self.assertEqual(reader_with(mercenaries=[(GIANT, 100.0)], merc_fields=False).read(STATE), 680)

    def test_unlearnable_element_contributes_zero(self):
        reader = reader_with(mercenaries=[(GIANT, 100.0)])
        reader.game.learn = lambda obj: None
        self.assertEqual(reader.read(STATE), 680)

    def test_list_read_failure_contributes_zero(self):
        reader = reader_with(mercenaries=[(GIANT, 100.0)])

        def boom(address):
            raise OSError('read failed')
        reader.game.read_list_ptrs = boom
        self.assertEqual(reader.read(STATE), 680)

    def test_non_finite_power_ignored(self):
        self.assertEqual(reader_with(mercenaries=[(GIANT, float('nan'))]).read(STATE), 680)

    def test_list_cached_for_a_second_but_size_change_refreshes(self):
        now = [10.0]
        reader = reader_with(clock=lambda: now[0], mercenaries=[(GIANT, 100.0)])
        game = reader.game
        self.assertEqual(reader.read(STATE), 780)
        reader.read(STATE)
        now[0] += 0.5
        reader.read(STATE)
        self.assertEqual(game.list_reads, 1)
        game.set_mercenaries([(GIANT, 100.0), (GIANT, 40.0)])       # size changed: refresh now
        self.assertEqual(reader.read(STATE), 820)
        self.assertEqual(game.list_reads, 2)
        game.f32[game.objects[1] + POWER_OFF] = 60.0                 # same size: picked up after 1 s
        now[0] += 0.5
        self.assertEqual(reader.read(STATE), 820)
        now[0] += 0.6
        self.assertEqual(reader.read(STATE), 840)
        self.assertEqual(game.list_reads, 3)


class SettingsPointerTests(unittest.TestCase):
    def test_port_returns_pointer_only(self):
        class Ins:
            def __init__(self, mnemonic, op_str, address, size=7):
                self.mnemonic, self.op_str, self.address, self.size = mnemonic, op_str, address, size

        class Dis:
            def disasm(self, data, va):
                return [Ins('mov', 'rax, qword ptr [rip + 0x100]', va),
                        Ins('mov', 'rcx, qword ptr [rax + 0x18]', va + 7)]

        class G:
            delta = 0x10

            def read_bytes(self, a, n):
                return b'\0' * n

            def read_u64(self, a):
                return {0x1000 + 7 + 0x100: 0x5000, 0x5000 + 0xb8: 0x6000, 0x6000 + 0x18: 0x7000}.get(a, 0)

        result = settings_pointer(G(), {'Player': {'Speed': (0x1000 - 0x10, [])}}, Dis())
        self.assertEqual(result, 0x7000)


class ReadOnlyTests(unittest.TestCase):
    def test_no_write_vocabulary(self):
        for path in (maxhp.__file__, os.path.join(os.path.dirname(maxhp.__file__), '..', 'tools', 'probe_maxhp.py')):
            with open(path, encoding='utf-8') as file:
                text = file.read().lower()
            for word in ('pymem', 'writeprocessmemory', 'write_float', 'virtualprotectex'):
                self.assertNotIn(word, text, path)


if __name__ == '__main__':
    unittest.main()
