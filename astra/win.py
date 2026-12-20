"""Small Win32 boundary. Import only on Windows."""
import ctypes as C
from ctypes import wintypes as W
import os
import time
from .protocol import Changed, Window

user = C.WinDLL("user32", use_last_error=True)
kernel = C.WinDLL("kernel32", use_last_error=True)
HWND = W.HWND


def bind(dll, name, result, *args):
    method = getattr(dll, name)
    method.restype = result
    method.argtypes = args
    return method


class Mouse(C.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("data", W.DWORD),
                ("flags", W.DWORD), ("time", W.DWORD), ("extra", C.c_size_t)]


class Keyboard(C.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", C.c_size_t)]


class Payload(C.Union):
    _fields_ = [("mouse", Mouse), ("key", Keyboard)]


class Input(C.Structure):
    _fields_ = [("kind", W.DWORD), ("body", Payload)]


assert C.sizeof(Input) == (40 if C.sizeof(HWND) == 8 else 28)
enumproc = C.WINFUNCTYPE(W.BOOL, HWND, W.LPARAM)
enum_windows = bind(user, "EnumWindows", W.BOOL, enumproc, W.LPARAM)
pid_for = bind(user, "GetWindowThreadProcessId", W.DWORD, HWND, C.POINTER(W.DWORD))
get_title = bind(user, "GetWindowTextW", C.c_int, HWND, W.LPWSTR, C.c_int)
get_class = bind(user, "GetClassNameW", C.c_int, HWND, W.LPWSTR, C.c_int)
visible = bind(user, "IsWindowVisible", W.BOOL, HWND)
minimized = bind(user, "IsIconic", W.BOOL, HWND)
rect = bind(user, "GetClientRect", W.BOOL, HWND, C.POINTER(W.RECT))
outer = bind(user, "GetWindowRect", W.BOOL, HWND, C.POINTER(W.RECT))
origin = bind(user, "ClientToScreen", W.BOOL, HWND, C.POINTER(W.POINT))
foreground = bind(user, "GetForegroundWindow", HWND)
activate = bind(user, "SetForegroundWindow", W.BOOL, HWND)
show = bind(user, "ShowWindow", W.BOOL, HWND, C.c_int)
at_point = bind(user, "WindowFromPoint", HWND, W.POINT)
ancestor = bind(user, "GetAncestor", HWND, HWND, W.UINT)
get_cursor = bind(user, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
set_cursor = bind(user, "SetCursorPos", W.BOOL, C.c_int, C.c_int)
down = bind(user, "GetAsyncKeyState", C.c_short, C.c_int)
send = bind(user, "SendInput", W.UINT, W.UINT, C.POINTER(Input), C.c_int)
open_process = bind(kernel, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
process_name = bind(kernel, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
close = bind(kernel, "CloseHandle", W.BOOL, W.HANDLE)

EXCLUDED = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe",
            "regedit.exe", "taskmgr.exe", "consent.exe", "logonui.exe", "keepass.exe",
            "keepassxc.exe", "1password.exe", "bitwarden.exe", "credentialuibroker.exe",
            "mmc.exe", "wt.exe", "wscript.exe", "cscript.exe", "powershell_ise.exe"}


def dpi():
    try:
        user.SetProcessDpiAwarenessContext(C.c_void_p(-4))
    except AttributeError:
        user.SetProcessDPIAware()


def window(hwnd):
    if not visible(hwnd):
        return
    title, cls = C.create_unicode_buffer(512), C.create_unicode_buffer(256)
    get_class(hwnd, cls, len(cls))
    if cls.value in {"Progman", "WorkerW", "Shell_TrayWnd", "ConsoleWindowClass", "#32770"}:
        return
    if not get_title(hwnd, title, len(title)):
        return
    pid = W.DWORD()
    pid_for(hwnd, C.byref(pid))
    if not pid.value or pid.value == os.getpid():
        return
    proc = open_process(0x1000, False, pid.value)
    if not proc:
        return
    try:
        buf, size = C.create_unicode_buffer(32768), W.DWORD(32768)
        if not process_name(proc, 0, buf, C.byref(size)):
            return
        app = os.path.basename(buf.value).lower()
    finally:
        close(proc)
    if app not in EXCLUDED:
        return Window(hwnd, pid.value, app, title.value)


def windows():
    result = []

    @enumproc
    def add(hwnd, _):
        item = window(hwnd)
        if item:
            result.append(item)
        return True
    enum_windows(add, 0)
    return result


def require(w, active=True):
    current = window(w.handle)
    if not current or current.pid != w.pid or current.app != w.app:
        raise RuntimeError("Выбранное окно закрыто или заменено")
    if active and (foreground() != w.handle or minimized(w.handle)):
        raise Changed("Фокус изменился. Вернитесь в " + w.label() + " и нажмите F8.")
    return current


def bounds(hwnd):
    r, p = W.RECT(), W.POINT()
    if not rect(hwnd, C.byref(r)) or not origin(hwnd, C.byref(p)) or r.right < 2 or r.bottom < 2:
        raise Changed("Не удалось проверить размеры окна")
    return p.x, p.y, p.x+r.right, p.y+r.bottom


def capture(hwnd, box, size):
    from PIL import Image, ImageGrab
    from io import BytesIO
    # Request a single HWND. Never fall back to grabbing the whole display.
    r = W.RECT()
    if not outer(hwnd, C.byref(r)):
        raise Changed("Не удалось проверить границы кадра")
    im = ImageGrab.grab(window=hwnd)
    l, t, right, bottom = box
    if im.size == (r.right-r.left, r.bottom-r.top):
        im = im.crop((l-r.left, t-r.top, right-r.left, bottom-r.top))
    if im.size != (right-l, bottom-t):
        raise Changed("Размер кадра отличается от окна. Проверьте масштаб или выключите зрение.")
    im.thumbnail((size, size), Image.Resampling.BILINEAR)
    out = BytesIO()
    im.convert("RGB").save(out, "JPEG", quality=78)
    return out.getvalue()


def cursor():
    p = W.POINT()
    if not get_cursor(C.byref(p)):
        raise Changed("Курсор недоступен")
    return p.x, p.y


def require_point(w, xy):
    if ancestor(at_point(W.POINT(*xy)), 2) != w.handle:
        raise Changed("Точка перекрыта или вышла за пределы выбранного окна")


def ensure_idle():
    if any(down(key) & 0x8000 for key in (1, 2, 4, 16, 17, 18, 91, 92)):
        raise Changed("Отпустите нажатые кнопки мыши и модификаторы")


def dispatch(events):
    batch = (Input * len(events))(*events)
    if send(len(batch), batch, C.sizeof(Input)) != len(batch):
        raise RuntimeError("Windows отклонила ввод. Проверьте, что приложение открыто без повышения прав.")


def key_event(vk=0, code=0, up=False):
    flags = (4 if code else 0) | (2 if up else 0) | (1 if 33 <= vk <= 40 else 0)
    return Input(1, Payload(key=Keyboard(vk, code, flags, 0, 0)))


KEYCODES = {"tab": 9, "shift": 16, "ctrl": 17, "enter": 13, "backspace": 8,
            "left": 37, "up": 38, "right": 39, "down": 40, "home": 36,
            "end": 35, "pageup": 33, "pagedown": 34, "a": 65, "f": 70, "z": 90}


def press(key):
    codes = [KEYCODES[k] for k in key.split("+")]
    dispatch([key_event(vk) for vk in codes] + [key_event(vk, up=True) for vk in reversed(codes)])


def type_text(text, check):
    for start in range(0, len(text), 16):
        data = text[start:start+16].encode("utf-16-le")
        events = [key_event(code=u, up=up) for u in memoryview(data).cast("H") for up in (False, True)]
        check()
        dispatch(events)
        time.sleep(.012)


def mouse(w, xy, action, check):
    require_point(w, xy)
    check()
    if not set_cursor(*xy):
        raise Changed("Не удалось переместить курсор")
    for n in range(2 if action.op == "double" else 1):
        time.sleep(.045 if n else .025)
        check()
        require_point(w, xy)
        if cursor() != xy:
            raise Changed("Пользователь переместил указатель")
        if action.op == "scroll":
            dispatch([Input(0, Payload(mouse=Mouse(0, 0, 120*action.amount, 0x800, 0, 0)))])
        else:
            dispatch([Input(0, Payload(mouse=Mouse(0, 0, 0, flag, 0, 0))) for flag in (2, 4)])
