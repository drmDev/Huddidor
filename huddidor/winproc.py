"""Process lookup and read-only access via the Win32 toolhelp API (no third-party deps).

The process handle is opened with PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION only,
so nothing in this package can modify the game's memory.
"""
import ctypes
import ctypes.wintypes as wt
import ntpath

PROCESS_VM_READ = 0x10
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ACCESS = PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION

TH32CS_SNAPPROCESS = 0x2
TH32CS_SNAPMODULE = 0x8
TH32CS_SNAPMODULE32 = 0x10
INVALID_HANDLE = ctypes.c_void_p(-1).value

_k32 = ctypes.WinDLL('kernel32', use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wt.DWORD),
                ('cntThreads', wt.DWORD), ('th32ParentProcessID', wt.DWORD),
                ('pcPriClassBase', wt.LONG), ('dwFlags', wt.DWORD), ('szExeFile', wt.WCHAR * 260)]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('th32ModuleID', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('GlblcntUsage', wt.DWORD), ('ProccntUsage', wt.DWORD),
                ('modBaseAddr', ctypes.c_void_p), ('modBaseSize', wt.DWORD),
                ('hModule', ctypes.c_void_p), ('szModule', wt.WCHAR * 256),
                ('szExePath', wt.WCHAR * 260)]


_k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
for _name in ('Process32FirstW', 'Process32NextW'):
    getattr(_k32, _name).argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    getattr(_k32, _name).restype = wt.BOOL
for _name in ('Module32FirstW', 'Module32NextW'):
    getattr(_k32, _name).argtypes = [ctypes.c_void_p, ctypes.POINTER(MODULEENTRY32W)]
    getattr(_k32, _name).restype = wt.BOOL
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.OpenProcess.restype = ctypes.c_void_p
_k32.CloseHandle.argtypes = [ctypes.c_void_p]
_k32.CloseHandle.restype = wt.BOOL
_k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
_k32.GetExitCodeProcess.restype = wt.BOOL
_k32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.QueryFullProcessImageNameW.restype = wt.BOOL
STILL_ACTIVE = 259


def _snapshot(flags, pid=0):
    handle = _k32.CreateToolhelp32Snapshot(flags, pid)
    if handle is None or handle == INVALID_HANDLE:
        return None
    return handle


def find_pid(exe_name):
    """PID of the first running process named exe_name (case-insensitive), or None."""
    snap = _snapshot(TH32CS_SNAPPROCESS)
    if snap is None:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = _k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == exe_name.lower():
                return entry.th32ProcessID
            ok = _k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        _k32.CloseHandle(snap)
    return None


def open_readonly(pid):
    """Open a process with read-only rights; raises OSError on failure."""
    handle = _k32.OpenProcess(ACCESS, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def pid_exe_name(pid):
    """File name of a process's executable (e.g. 'KORRIDOR.exe'), or None.

    Uses a PROCESS_QUERY_LIMITED_INFORMATION handle only: it cannot even read memory.
    """
    if not pid:
        return None
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wt.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not _k32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return ntpath.basename(buffer.value) or None
    finally:
        _k32.CloseHandle(handle)


def module_base(pid, module):
    """(base address, size) of a loaded module in the process, or None."""
    snap = _snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap is None:
        return None
    try:
        entry = MODULEENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = _k32.Module32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szModule.lower() == module.lower():
                return entry.modBaseAddr, entry.modBaseSize
            ok = _k32.Module32NextW(snap, ctypes.byref(entry))
    finally:
        _k32.CloseHandle(snap)
    return None


def close(handle):
    if handle:
        _k32.CloseHandle(handle)


def is_alive(handle):
    """True while the process behind a handle (from open_readonly) is still running."""
    if not handle:
        return False
    code = wt.DWORD()
    if not _k32.GetExitCodeProcess(handle, ctypes.byref(code)):
        return False
    return code.value == STILL_ACTIVE
