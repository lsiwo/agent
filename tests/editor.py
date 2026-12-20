"""Private, disposable UI test fixture. Never opens user documents."""
import ctypes as C
from ctypes import wintypes as W
from astra import win


def start():
    win.dpi()
    create = win.bind(win.user, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                      C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)
    focus = win.bind(win.user, "SetFocus", W.HWND, W.HWND)
    hwnd = create(0, "STATIC", "Astra temporary test editor", 0x10CF0000, 40, 100, 520, 400,
                  None, None, None, None)
    if not hwnd:
        raise C.WinError()
    edit = create(0x200, "EDIT", "", 0x50010080, 20, 45, 445, 42, hwnd, 101, None, None)
    button = create(0, "BUTTON", "Test", 0x50010000, 20, 120, 160, 45, hwnd, 102, None, None)
    if not edit or not button:
        raise C.WinError()
    win.activate(hwnd)
    focus(edit)
    print(hwnd, edit, flush=True)
    msg = W.MSG()
    while win.user.GetMessageW(C.byref(msg), None, 0, 0) > 0:
        win.user.TranslateMessage(C.byref(msg))
        win.user.DispatchMessageW(C.byref(msg))


if __name__ == "__main__":
    start()
