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
