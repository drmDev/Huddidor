"""Tests for winproc (process lookup, read-only access) and the package-wide no-write guard."""
import glob
import os
import sys
import unittest

from huddidor import winproc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class WinprocTests(unittest.TestCase):
    def test_missing_process_returns_none(self):
        self.assertIsNone(winproc.find_pid('definitely_not_running_huddidor.exe'))

    def test_finds_current_python_process(self):
        name = os.path.basename(sys.executable)
        self.assertIsNotNone(winproc.find_pid(name))

    def test_readonly_access_mask_has_no_write_rights(self):
        PROCESS_VM_WRITE, PROCESS_VM_OPERATION, PROCESS_ALL_ACCESS = 0x20, 0x8, 0x1F0FFF
        self.assertEqual(winproc.ACCESS & (PROCESS_VM_WRITE | PROCESS_VM_OPERATION), 0)
        self.assertNotEqual(winproc.ACCESS, PROCESS_ALL_ACCESS)

    def test_is_alive_true_for_current_process(self):
        handle = winproc.open_readonly(os.getpid())
        try:
            self.assertTrue(winproc.is_alive(handle))
        finally:
            winproc.close(handle)

    def test_is_alive_false_after_process_exits(self):
        import subprocess
        child = subprocess.Popen([sys.executable, '-c', 'pass'])
        handle = winproc.open_readonly(child.pid)    # open while it exists; handle outlives the process
        try:
            child.wait(timeout=30)
            self.assertFalse(winproc.is_alive(handle))
        finally:
            winproc.close(handle)

    def test_is_alive_false_for_no_handle(self):
        self.assertFalse(winproc.is_alive(None))

    def test_pid_exe_name_of_own_process(self):
        self.assertEqual(winproc.pid_exe_name(os.getpid()).lower(), os.path.basename(sys.executable).lower())

    def test_pid_exe_name_unknown_pid(self):
        self.assertIsNone(winproc.pid_exe_name(0))
        self.assertIsNone(winproc.pid_exe_name(None))

    def test_module_base_of_own_process(self):
        base = winproc.module_base(os.getpid(), 'kernel32.dll')
        self.assertTrue(base and base[0] > 0 and base[1] > 0)


class NoWritePathTests(unittest.TestCase):
    def test_package_never_writes_process_memory(self):
        paths = (glob.glob(os.path.join(ROOT, 'huddidor', '**', '*.py'), recursive=True)
                 + glob.glob(os.path.join(ROOT, 'tools', '*.py')) + [os.path.join(ROOT, 'huddidor.py')])
        self.assertIn(os.path.join(ROOT, 'tools', 'probe_maxhp.py'), paths)
        for path in paths:
            with open(path, encoding='utf-8') as file:
                text = file.read()
            for banned in ('WriteProcessMemory', 'pymem', 'write_float', 'VirtualProtectEx'):
                self.assertNotIn(banned, text, path)


if __name__ == '__main__':
    unittest.main()
