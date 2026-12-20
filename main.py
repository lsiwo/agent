import sys
import time
from pathlib import Path


def main():
    if "--demo" in sys.argv:
        from astra.engine import Session
        from astra.training import Notebook, PAD, Example, GOAL
        desk = Notebook()
        result = Session(desk, Example(), GOAL, [PAD], lambda *args: None, mode="auto", delay=0).run()
        if desk.text != "Привет" or desk.observations != 2:
            raise RuntimeError(result)
        if sys.stdout:
            sys.stdout.reconfigure(errors="replace")
            print(result)
        return
    if sys.platform == "win32":
        from astra import win
        win.dpi()
    import tkinter as tk
    from astra.ui import Panel
    check = "--self-test" in sys.argv
    root = tk.Tk()
    ui = Panel(root, scan=not check)
    if not check:
        root.mainloop()
        return
    try:
        if sys.platform == "win32":
            from astra.desktop import Desktop
            from astra.overlay import Overlay
            import vosk
            import sounddevice
            with Desktop() as desk:
                if not desk.uia.GetRootElement():
                    raise RuntimeError("UIA initialization failed")
            overlay = Overlay(root)
            overlay.display("Тест", (60, 60))
            root.update()
            overlay.hide()
        ui.start("demo")
        deadline = time.monotonic() + 10
        while ui.session and time.monotonic() < deadline:
            root.update()
            time.sleep(.02)
        if "Тест пройден" not in ui.log.get("1.0", "end"):
            raise RuntimeError("Offline walkthrough failed")
    finally:
        root.destroy()


if __name__ == "__main__":
    if "--self-test" in sys.argv and getattr(sys, "frozen", False):
        try:
            main()
        except Exception:
            import traceback
            Path("astra-self-test.log").write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(1)
    else:
        main()
