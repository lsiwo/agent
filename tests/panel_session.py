"""CI end-to-end: real Tk + local test server + UIA + SendInput, no user windows."""
import os
import subprocess
import sys
import time
import tkinter as tk
from http.server import ThreadingHTTPServer
from threading import Thread
from astra import win
from astra.ui import Panel
from astra.training import GOAL
from tests.test_http import Handler


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Only run this smoke test on the CI desktop")
    win.dpi()
    root = tk.Tk()
    panel = Panel(root, scan=False)
    root.update()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, subprocess.Popen(
            [sys.executable, "-m", "tests.editor"], stdout=subprocess.PIPE, text=True) as child:
        try:
            server.paths = []
            server.code = 200
            Thread(target=server.serve_forever, daemon=True).start()
            hwnd, _ = map(int, child.stdout.readline().split())
            time.sleep(.25)
            panel.refresh()
            index = next(i for i, win in enumerate(panel.windows)
                         if win.handle == hwnd and win.pid == child.pid)
            panel.winlist.selection_set(index)
            panel.port.set(server.server_port)
            panel.model.set("mock")
            panel.task.insert("1.0", GOAL)
            root.update()
            panel.start("live")
            deadline = time.monotonic() + 15
            approved = False
            while panel.session and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
                if panel.ticket:
                    if approved:
                        raise AssertionError("Unexpected second action")
                    assert panel.session.windows[0].pid == child.pid
                    panel.confirm()
                    approved = True
                if panel.session and panel.session.paused:
                    break
            result = panel.log.get("1.0", "end")
            print(result)
            assert approved and not panel.session and "Ответ модели" in result
            assert server.paths == ["/v1/chat/completions"]*2
        finally:
            panel.close()
            child.terminate()
            server.shutdown()


if __name__ == "__main__":
    main()
