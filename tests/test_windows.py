import sys
import unittest


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class WindowsTest(unittest.TestCase):
    def test_native(self):
        from astra import win
        from astra.desktop import Desktop
        win.dpi()
        self.assertIsInstance(win.windows(), list)
        self.assertGreater(win.C.sizeof(win.Input), 0)
        with Desktop() as desk:
            self.assertTrue(desk.uia.GetRootElement())
            self.assertIn("Button", desk.roles.values())

    def test_capture_and_walk_own_window(self):
        import tkinter as tk
        from astra import win
        from astra.desktop import Desktop
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("480x280+30+30")
        tk.Button(root, text="Проверка").pack()
        root.update()
        hwnd = win.ancestor(root.winfo_id(), 2)
        box = win.bounds(hwnd)
        self.assertTrue(win.capture(hwnd, box, 768).startswith(b"\xff\xd8"))
        with Desktop() as desk:
            self.assertIsInstance(desk.elements(hwnd, box, lambda: None), tuple)

    def test_ui_layout_and_shortcuts(self):
        import time
        import tkinter as tk
        from astra.ui import Panel
        from astra.overlay import Shortcuts
        root = tk.Tk()
        self.addCleanup(root.destroy)
        panel = Panel(root, scan=False)
        root.geometry("910x630")
        root.update()
        for widget in (panel.speed, panel.limit, panel.winlist, panel.log, panel.primary,
                       panel.voice, panel.task, panel.port, panel.search):
            self.assertTrue(widget.winfo_ismapped(), str(widget))
            self.assertGreater(widget.winfo_height(), 10, str(widget))
            self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                 root.winfo_rootx() + root.winfo_width(), str(widget))
        keys = Shortcuts(panel.emit)
        keys.start()
        time.sleep(.06)
        self.assertTrue(keys.worker.is_alive())
        keys.close()
        self.assertFalse(keys.worker.is_alive())
