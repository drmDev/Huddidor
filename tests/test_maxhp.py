"""Unit tests for the max HP formula and MaxHPReader using a fake Game."""
import os
import re
import struct
import unittest

from huddidor import maxhp
from huddidor.maxhp import MaxHPReader, compute_max_hp, settings_pointer

SETTINGS, LIST, ITEMS, STATIC_ADDR = 0x1000, 0x2000, 0x3000, 0x4000


class FakeGame:
    delta = 0

    def __init__(self, base_hp=600, per_mark=10, bonuses=None, size=64, settings_fields=True, static=True):
        self.mem = {}
        self.f32 = {SETTINGS + 0x20: base_hp, SETTINGS + 0x24: per_mark}
        self.settings_fields = settings_fields
        self.static_ok = static
        self.size = size
        self.mem[STATIC_ADDR] = LIST
        self.mem[LIST + 0x10] = ITEMS
        self.i32 = {LIST + 0x18: size}
        for index, value in (bonuses or {}).items():
            self.f32[ITEMS + 0x20 + 4 * index] = value
        self.u64_reads = 0

    def off(self, cls, name):
        if not self.settings_fields:
            return None
        return {'baseHP': 0x20, 'baseHPPerMark': 0x24}.get(name)

    def static(self, cls, field):
        return STATIC_ADDR if self.static_ok else 0

    def read_u64(self, address):
        self.u64_reads += 1
        return self.mem.get(address, 0)

    def read_i32(self, address):
        return self.i32.get(address, 0)

    def read_f32(self, address):
        return self.f32.get(address, 0.0)


def reader_with(pointer=SETTINGS, **kwargs):
    return MaxHPReader(FakeGame(**kwargs), code_index={}, pointer_finder=lambda *a: pointer)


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
        self.assertAlmostEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, -200), 600 * 1e-5)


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
