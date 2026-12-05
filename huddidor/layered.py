"""A click-through, topmost, no-activate popup drawn with per-pixel alpha (UpdateLayeredWindow).

Derived from the korribrr mod's alert_window.py (same author's project), generalised so the
caller supplies the premultiplied BGRA pixels. The bitmap is uploaded into a DIB section only
when a new bytes object is passed; repeated updates with the same bytes just move the window or
change its constant alpha, which is cheap.

A LayeredWindow must be created, updated and destroyed on one thread, and that thread must pump
its messages (see pump()).
"""
import ctypes
import ctypes.wintypes as wt

_user32 = ctypes.WinDLL('user32', use_last_error=True)
_gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
_kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x8, 0x20, 0x80
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
EX_STYLE = WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
SW_HIDE = 0
HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x4, 0x10, 0x40
ULW_ALPHA = 2
AC_SRC_OVER, AC_SRC_ALPHA = 0, 1
PM_REMOVE = 1


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte),
                ('SourceConstantAlpha', ctypes.c_ubyte), ('AlphaFormat', ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG),
                ('biPlanes', wt.WORD), ('biBitCount', wt.WORD), ('biCompression', wt.DWORD),
                ('biSizeImage', wt.DWORD), ('biXPelsPerMeter', wt.LONG), ('biYPelsPerMeter', wt.LONG),
                ('biClrUsed', wt.DWORD), ('biClrImportant', wt.DWORD)]


def _bind():
    _user32.CreateWindowExW.restype = wt.HWND
    _user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU,
                                        wt.HINSTANCE, wt.LPVOID]
    _user32.DestroyWindow.argtypes = [wt.HWND]
    _user32.DestroyWindow.restype = wt.BOOL
    _user32.IsWindow.argtypes = [wt.HWND]
    _user32.IsWindow.restype = wt.BOOL
    _user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wt.BOOL
    _user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, wt.UINT]
    _user32.SetWindowPos.restype = wt.BOOL
    _user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT),
                                            ctypes.POINTER(wt.SIZE), wt.HDC, ctypes.POINTER(wt.POINT),
                                            wt.DWORD, ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
    _user32.UpdateLayeredWindow.restype = wt.BOOL
    _user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
    _user32.PeekMessageW.restype = wt.BOOL
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    _user32.TranslateMessage.restype = wt.BOOL
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    _user32.DispatchMessageW.restype = ctypes.c_ssize_t
    _gdi32.CreateCompatibleDC.restype = wt.HDC
    _gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    _gdi32.CreateDIBSection.restype = wt.HBITMAP
    _gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.c_void_p,
                                        wt.HANDLE, wt.DWORD]
    _gdi32.SelectObject.restype = wt.HGDIOBJ
    _gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    _gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    _gdi32.DeleteObject.restype = wt.BOOL
    _gdi32.DeleteDC.argtypes = [wt.HDC]
    _gdi32.DeleteDC.restype = wt.BOOL
    _kernel32.GetModuleHandleW.restype = wt.HMODULE
    _kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]


_bind()


def pump():
    """Dispatch every pending message for windows owned by the calling thread."""
    msg = wt.MSG()
    while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
        _user32.TranslateMessage(ctypes.byref(msg))
        _user32.DispatchMessageW(ctypes.byref(msg))


def is_window(hwnd):
    return bool(hwnd) and bool(_user32.IsWindow(hwnd))


class LayeredWindow:
    def __init__(self, name='overlay'):
        self.name = name
        self.hwnd = None
        self.failed = False
        self.visible = False
        self._memdc = None
        self._bitmap = None
        self._old = None
        self._data = None
        self._size = (0, 0)
        self._pos = None

    # ------------------------------------------------------------------ lifecycle
    def create(self):
        """Create the hidden popup. Returns False (and marks the window failed) on any error."""
        try:
            self.hwnd = _user32.CreateWindowExW(EX_STYLE, 'Static', None, WS_POPUP, 0, 0, 1, 1, None,
                                                None, _kernel32.GetModuleHandleW(None), None)
            if not self.hwnd:
                raise OSError('CreateWindowExW failed (%d)' % ctypes.get_last_error())
            return True
        except Exception as error:
            self._fail(error)
            return False

    def destroy(self):
        self._free_bitmap()
        if self.hwnd:
            try:
                _user32.DestroyWindow(self.hwnd)
            except Exception:
                pass
        self.hwnd = None
        self.visible = False
        self._pos = None

    def _fail(self, error):
        print('%s window disabled: %s' % (self.name, error), flush=True)
        self.failed = True
        try:
            self.hide()
        except Exception:
            pass

    def _free_bitmap(self):
        if self._memdc and self._old:
            _gdi32.SelectObject(self._memdc, self._old)
        if self._bitmap:
            _gdi32.DeleteObject(self._bitmap)
        if self._memdc:
            _gdi32.DeleteDC(self._memdc)
        self._bitmap = None
        self._memdc = None
        self._old = None
        self._data = None

    def _upload(self, width, height, data):
        if len(data) != width * height * 4:
            raise ValueError('bitmap is %d bytes, expected %d' % (len(data), width * height * 4))
        self._free_bitmap()
        memdc = _gdi32.CreateCompatibleDC(None)
        if not memdc:
            raise OSError('CreateCompatibleDC failed')
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        bitmap = _gdi32.CreateDIBSection(memdc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        if not bitmap or not bits:
            _gdi32.DeleteDC(memdc)
            raise OSError('CreateDIBSection failed')
        ctypes.memmove(bits, data, len(data))
        self._old = _gdi32.SelectObject(memdc, bitmap)
        self._memdc, self._bitmap = memdc, bitmap
        self._data = data
        self._size = (width, height)

    # ------------------------------------------------------------------ display
    def update(self, image_bgra, size, pos, alpha=1.0):
        """Show premultiplied BGRA pixels of `size` at screen `pos` with constant `alpha` (0..1).

        The DIB is re-uploaded only when `image_bgra` is a different bytes object than last time.
        Returns True on success; on failure the window is hidden and marked failed.
        """
        if self.failed or not self.hwnd:
            return False
        try:
            width, height = int(size[0]), int(size[1])
            if image_bgra is not self._data or (width, height) != self._size:
                self._upload(width, height, image_bgra)
            point = wt.POINT(int(pos[0]), int(pos[1]))
            dims = wt.SIZE(width, height)
            source = wt.POINT(0, 0)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, max(0, min(255, int(round(255 * alpha)))), AC_SRC_ALPHA)
            ok = _user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(point), ctypes.byref(dims),
                                             self._memdc, ctypes.byref(source), 0, ctypes.byref(blend),
                                             ULW_ALPHA)
            if not ok:
                raise OSError('UpdateLayeredWindow failed (%d)' % ctypes.get_last_error())
            self._pos = (point.x, point.y)
            if not self.visible:
                _user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                     SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
                self.visible = True
            return True
        except Exception as error:
            self._fail(error)
            return False

    def move(self, pos):
        """Reposition without touching the pixels. Returns True on success."""
        if self.failed or not self.hwnd:
            return False
        pos = (int(pos[0]), int(pos[1]))
        if pos == self._pos:
            return True
        try:
            if not _user32.SetWindowPos(self.hwnd, None, pos[0], pos[1], 0, 0,
                                        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE):
                raise OSError('SetWindowPos failed (%d)' % ctypes.get_last_error())
            self._pos = pos
            return True
        except Exception as error:
            self._fail(error)
            return False

    def hide(self):
        if self.visible and self.hwnd:
            _user32.ShowWindow(self.hwnd, SW_HIDE)
        self.visible = False
