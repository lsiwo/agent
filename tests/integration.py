"""Run only on a fresh Windows CI desktop. All input is restricted to tests.editor."""
import os
import subprocess
import sys
import time
import tkinter as tk
from astra import win
from astra.desktop import Desktop
from astra.overlay import Overlay
from astra.protocol import Action


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Only run this smoke test on the CI desktop")
    win.dpi()
    root = tk.Tk()
    root.withdraw()
    hud = Overlay(root)
    with subprocess.Popen([sys.executable, "-m", "tests.editor"], stdout=subprocess.PIPE,
                          text=True) as child:
        try:
            hwnd, edit = map(int, child.stdout.readline().split())
            w = win.window(hwnd)
            if not w or w.pid != child.pid or w.title != "Astra temporary test editor":
                raise RuntimeError("Wrong fixture")
            time.sleep(.4)
            with Desktop() as desk:
                check = lambda: win.require(w)
                frame = desk.observe(w, 768, lambda: None)
                print(frame.focus, frame.controls, len(frame.jpeg))
                assert frame.focus.startswith("Edit/") and frame.jpeg
                assert any(c.name == "Test" for c in frame.controls)
                hud.display("Проверка", (170, 210))
                root.update()
                check()
                hud.hide()
                root.update()
                action = Action("type", text="Привет Astra")
                desk.verify(frame, action, check)
                desk.perform(frame, action, check)
                time.sleep(.25)
                text = win.C.create_unicode_buffer(200)
                get = win.bind(win.user, "SendMessageW", win.W.LPARAM, win.HWND, win.W.UINT,
                               win.W.WPARAM, win.W.LPARAM)
                get(edit, 13, len(text), win.C.addressof(text))
                assert text.value == action.text, repr(text.value)
                after = desk.observe(w, 0, check)
                print("Verified Win32 Unicode input. UIA text:", repr(after.text))
                assert after.text == action.text, "The model must see the text it just typed"
                target = next(i for i, el in enumerate(after.controls, 1) if el.name == "Test")
                click = Action("click", target=target)
                desk.verify(after, click, check)
                desk.perform(after, click, check)
                time.sleep(.2)
                assert desk.focus()[1].startswith("Button/")
                print("Verified click in isolated editor")
        finally:
            child.terminate()
            root.destroy()


if __name__ == "__main__":
    main()
