"""Unit tests for the memory read primitives, with read_bytes stubbed out."""
import struct
import unittest
from unittest import mock

from huddidor import memory
from huddidor.memory import Game


def make_game(data):
    """A Game whose read_bytes returns canned bytes keyed by (address, length)."""
    game = Game.__new__(Game)
    game.read_bytes = lambda address, length: data.get((address, length))
    return game


class AliveTests(unittest.TestCase):
    def test_alive_follows_process_state_and_closed_handle(self):
        import os
        from huddidor import winproc
        game = Game.__new__(Game)
        game.handle = winproc.open_readonly(os.getpid())
        self.assertTrue(game.alive())
        game.close()
        self.assertFalse(game.alive())


class InitCleanupTests(unittest.TestCase):
    def _patched(self, module=(0x180000000, 0x1000)):
        closed = []
        patches = [mock.patch.object(memory.winproc, 'find_pid', return_value=1234),
                   mock.patch.object(memory.winproc, 'open_readonly', return_value=0xABC),
                   mock.patch.object(memory.winproc, 'module_base', return_value=module),
                   mock.patch.object(memory.winproc, 'close', side_effect=closed.append)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return closed

    def test_bad_cache_closes_handle(self):
        closed = self._patched()
        with self.assertRaises(KeyError):
            Game({'image_base': 0x180000000, 'fields': {}})        # 'slots' missing
        self.assertEqual(closed, [0xABC])

    def test_missing_module_closes_handle(self):
        closed = self._patched(module=None)
        with self.assertRaises(OSError):
            Game({'image_base': 0, 'slots': [], 'fields': {}})
        self.assertEqual(closed, [0xABC])

    def test_success_keeps_handle_open(self):
        closed = self._patched()
        game = Game({'image_base': 0x180000000, 'slots': [0x180000010], 'fields': {}})
        self.assertEqual((game.handle, game.slots, closed), (0xABC, [0x180000010], []))


class ReadPrimitiveTests(unittest.TestCase):
    def test_read_u64(self):
        game = make_game({(0x100, 8): struct.pack('<Q', 0xDEADBEEF)})
        self.assertEqual(game.read_u64(0x100), 0xDEADBEEF)

    def test_read_i32(self):
        game = make_game({(0x100, 4): struct.pack('<i', -7)})
        self.assertEqual(game.read_i32(0x100), -7)

    def test_read_f32(self):
        game = make_game({(0x100, 4): struct.pack('<f', 2.5)})
        self.assertAlmostEqual(game.read_f32(0x100), 2.5)

    def test_read_u8(self):
        game = make_game({(0x100, 1): b'\x05'})
        self.assertEqual(game.read_u8(0x100), 5)

    def test_missing_returns_defaults(self):
        game = make_game({})
        self.assertEqual(game.read_u64(0x100), 0)
        self.assertEqual(game.read_i32(0x100), 0)
        self.assertEqual(game.read_f32(0x100), 0.0)
        self.assertEqual(game.read_u8(0x100), 0)

    def test_read_cstr(self):
        game = make_game({(0x200, 8): b'abc\0xyz'})
        self.assertEqual(game.read_cstr(0x200, 8), 'abc')

    def test_read_cstr_null_address(self):
        self.assertIsNone(make_game({}).read_cstr(0))

    def test_read_string(self):
        text = 'hey'
        game = make_game({
            (0x310, 4): struct.pack('<i', len(text)),
            (0x314, len(text) * 2): text.encode('utf-16-le'),
        })
        self.assertEqual(game.read_string(0x300), text)

    def test_read_string_bad_length(self):
        game = make_game({(0x310, 4): struct.pack('<i', 99999)})
        self.assertIsNone(game.read_string(0x300))

    def test_read_array(self):
        game = make_game({(0x418, 8): struct.pack('<Q', 5)})
        self.assertEqual(game.read_array(0x400), (0x420, 5))

    def test_read_array_null(self):
        self.assertEqual(make_game({}).read_array(0), (0, 0))

    def test_read_array_huge_length_clamped(self):
        game = make_game({(0x418, 8): struct.pack('<Q', 2_000_000)})
        self.assertEqual(game.read_array(0x400), (0x420, 0))

    def test_read_list_ptrs(self):
        game = make_game({
            (0x510, 8): struct.pack('<Q', 0x600),
            (0x518, 4): struct.pack('<i', 2),
            (0x618, 8): struct.pack('<Q', 2),
            (0x620, 16): struct.pack('<QQ', 0xAAAA, 0xBBBB),
        })
        self.assertEqual(game.read_list_ptrs(0x500), [0xAAAA, 0xBBBB])

    def test_read_list_ptrs_null(self):
        self.assertEqual(make_game({}).read_list_ptrs(0), [])


if __name__ == '__main__':
    unittest.main()
