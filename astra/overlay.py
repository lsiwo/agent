"""Non-activating Windows hints and task-scoped hotkeys."""
import ctypes as C
from ctypes import wintypes as W
from threading import Event, Thread
import time
import tkinter as tk
from . import win


class Shortcuts:
    def __init__(self, emit):
        self.emit = emit
        self.closed = Event()
        self.ready = Event()
        self.ok = False
        self.worker = Thread(target=self.listen, daemon=True)

    def start(self):
        self.worker.start()
        self.ready.wait(1)
        if not self.ok:
            self.close()
            raise RuntimeError("F8 или F9 уже заняты. Освободите сочетания и повторите запуск.")

    def close(self):
        self.closed.set()
        self.worker.join(timeout=.5)

    def listen(self):
        register = win.bind(win.user, "RegisterHotKey", W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
        unregister = win.bind(win.user, "UnregisterHotKey", W.BOOL, W.HWND, C.c_int)
        peek = win.bind(win.user, "PeekMessageW", W.BOOL, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)
        keys = []
        try:
            for code in (0x77, 0x78):
                if not register(None, code, 0x4000, code):  # MOD_NOREPEAT
                    return
                keys.append(code)
            self.ok = True
            self.ready.set()
            msg, was_down, last = W.MSG(), False, -10
            while not self.closed.wait(.02):
                while peek(C.byref(msg), None, 0x312, 0x312, 1):
                    self.emit("hot", ("pause" if msg.wParam == 0x77 else "confirm", time.monotonic()))
                # Check only Escape. No text hooks or recording of user input.
                pressed = bool(win.down(27) & 0x8000)
                if pressed and not was_down:
                    now = time.monotonic()
                    if now-last < 1:
                        self.emit("hot", ("stop", now))
                    last = now
                was_down = pressed
        finally:
            for code in keys:
                unregister(None, code)
            self.ready.set()


class Overlay:
    def __init__(self, root):
        self.root = root
        self.timer = None
        self.note = self.panel("#242642")
        self.label = tk.Label(self.note, bg="#242642", fg="#f7f7ff", font=("Segoe UI", -15),
                              padx=18, pady=12, wraplength=480, justify="left")
        self.label.pack()
        self.ring = self.panel("#ff00ff")
        self.ring.attributes("-transparentcolor", "#ff00ff")
        c = tk.Canvas(self.ring, width=58, height=58, bg="#ff00ff", highlightthickness=0)
        c.pack()
        c.create_oval(5, 5, 53, 53, outline="#1c1c38", width=7)
        c.create_oval(5, 5, 53, 53, outline="#7df7e4", width=4)
        c.create_oval(25, 25, 33, 33, fill="#7df7e4", outline="#1c1c38")

    def panel(self, color):
        pop = tk.Toplevel(self.root, bg=color)
        pop.withdraw()
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        pop.attributes("-alpha", .97)
        pop.update_idletasks()
        hwnd = win.ancestor(pop.winfo_id(), 2)
        get = win.bind(win.user, "GetWindowLongW", W.LONG, W.HWND, C.c_int)
        put = win.bind(win.user, "SetWindowLongW", W.LONG, W.HWND, C.c_int, W.LONG)
        # NOACTIVATE | LAYERED | TRANSPARENT | TOOLWINDOW
        put(hwnd, -20, get(hwnd, -20) | 0x80800A0)
        return pop

    def place(self, pop, x, y):
        pop.update_idletasks()
        pop.geometry(f"+{max(0, x)}+{max(0, y)}")
        pop.deiconify()
        pos = win.bind(win.user, "SetWindowPos", W.BOOL, W.HWND, W.HWND, C.c_int, C.c_int,
                       C.c_int, C.c_int, W.UINT)
        pos(win.ancestor(pop.winfo_id(), 2), -1, x, y, 0, 0, 0x11)

    def hide(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.note.withdraw()
        self.ring.withdraw()

    def display(self, text, point=None, seconds=0):
        self.hide()
        self.label.config(text=text)
        self.note.update_idletasks()
        x = max(10, (self.root.winfo_screenwidth()-self.note.winfo_reqwidth())//2)
        y = 18
        if point and point[1] < self.note.winfo_reqheight()+60:
            y = max(20, self.root.winfo_screenheight()-self.note.winfo_reqheight()-72)
        self.place(self.note, x, y)
        if point:
            self.place(self.ring, point[0]-29, point[1]-29)
        if seconds:
            self.timer = self.root.after(seconds*1000, self.hide)
