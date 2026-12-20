"""Native Russian control panel. All Tk calls stay on the main thread."""
import math
from queue import Empty, Queue
import sys
import threading
import time
import tkinter as tk
from tkinter import simpledialog, ttk
from . import VERSION
from .local import Client, PORTS, discover
from .engine import Session
from .training import Example, GOAL, Notebook, PAD
from .voice import Dictation

BG = "#0e1019"
CARD = "#171b29"
EDGE = "#2a3043"
INK = "#f3f5ff"
DIM = "#abb4cf"
SOFT = "#252b40"
IRIS = "#b9adff"
MINT = "#81edce"
WARN = "#ffb2b4"
MODES = {"Подсказка": "guide", "По шагам": "review", "Авто": "auto"}
SIZES = {"Текст · UI Automation": 0, "Зрение · 768 px": 768, "Зрение · 1152 px": 1152,
         "Зрение · 1536 px": 1536}
SPEED = {"Быстро": .14, "Баланс": .35, "Медленно": .8}


def font(size=14, bold=False):
    return ("Segoe UI", -size, "bold" if bold else "normal")


def panel(parent, color=CARD, border=0):
    return tk.Frame(parent, bg=color, highlightthickness=border, highlightbackground=EDGE)


def label(parent, text="", color=INK, size=14, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=font(size, bold),
                    anchor="w", justify="left", bd=0, **kwargs)


def button(parent, text, cmd, bg=SOFT, fg=INK, **kw):
    return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, bd=0, relief="flat",
                     activebackground=IRIS, activeforeground=BG, disabledforeground="#768097",
                     cursor="hand2", font=font(14, True), padx=13, pady=8,
                     highlightthickness=0, **kw)


def combo(parent, values, width=15, state="readonly"):
    box = ttk.Combobox(parent, values=tuple(values), width=width, font=font(), state=state)
    if values:
        box.current(0)
    return box


def art(canvas):
    """Vector motif. Draw only when the header changes size."""
    canvas.delete("all")
    w = canvas.winfo_width()
    for i in range(23):
        pts = []
        for x in range(0, w+3, 3):
            u = x / max(w, 1)
            pts += [x, 36 + (i-11)*1.3 + math.sin(7*u+i*.085)*21*math.sin(math.pi*u)]
        color = "#%02x%02x%02x" % (115+i*3, 226-i*6, 212+i)
        canvas.create_line(pts, fill=color, smooth=True, width=1)
    for x, y in ((w*.18, 19), (w*.73, 52), (w*.57, 14)):
        canvas.create_polygon(x, y-5, x+1, y-1, x+5, y, x+1, y+1, x, y+5, x-1, y+1,
                              x-5, y, x-1, y-1, fill=INK)


class Panel:
    def __init__(self, root, scan=True):
        self.root, self.queue = root, Queue()
        self.session = self.ticket = self.shortcuts = self.hud = self.microphone = None
        self.windows = []
        self.auth = None
        self.endpoints = {}
        self.dictation = Dictation()
        self.sandbox = False
        self.pointing = False
        self.scan_busy = False
        self.mode = tk.StringVar(value="По шагам")
        self.elapsed = tk.StringVar(value="Нет запросов")
        self.state = tk.StringVar(value="Выберите окно и задайте цель")
        self.connection = tk.StringVar(value="Поиск сервера…" if scan else "Сервер не выбран")
        root.title("Re:Astra   •   " + VERSION)
        root.geometry(f"{min(1080,root.winfo_screenwidth()-32)}x{min(745,root.winfo_screenheight()-82)}")
        root.minsize(910, 630)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=SOFT, background=SOFT, foreground=INK,
                        arrowcolor=DIM, padding=6, bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
        style.map("TCombobox", fieldbackground=[("readonly", SOFT)], foreground=[("readonly", INK)],
                  selectbackground=[("readonly", SOFT)], selectforeground=[("readonly", INK)])
        root.option_add("*TCombobox*Listbox.background", SOFT)
        root.option_add("*TCombobox*Listbox.foreground", INK)
        bar = panel(root, BG)
        bar.pack(fill="x", padx=24, pady=(13, 12))
        label(bar, "✦", MINT, 25).pack(side="left", padx=(0, 8))
        label(bar, "Re:Astra", INK, 23, True).pack(side="left")
        label(bar, "  /  Локальный агент", DIM).pack(side="left")
        label(bar, "F8   Пауза     ·     F9   Разрешить     ·     Esc × 2   Стоп", DIM, 13).pack(side="right")
        body = panel(root, BG)
        body.pack(fill="both", expand=True, padx=22, pady=(0, 18))
        left = panel(body, CARD, 1)
        left.pack(side="left", fill="y", padx=(0, 14))
        left.configure(width=300)
        left.pack_propagate(False)
        side = panel(left)
        side.pack(fill="both", expand=True, padx=16, pady=15)
        self.sidebar(side)
        right = panel(body, BG)
        right.pack(side="left", fill="both", expand=True)
        self.composer(right)
        self.timeline(right)
        self.set_mode()
        self.controls(False)
        if scan:
            self.refresh()
            self.find()
        self.root.after(35, self.poll)

    def sidebar(self, side):
        title = panel(side)
        title.pack(fill="x")
        label(title, "Локальная модель", INK, 17, True).pack(side="left")
        button(title, "Ключ", self.set_key, bg=CARD, fg=IRIS).pack(side="right")
        label(side, textvariable=self.connection, color=MINT, size=13).pack(fill="x", pady=(3, 9))
        r = panel(side)
        r.pack(fill="x")
        label(r, "127.0.0.1  /", DIM, 13).pack(side="left")
        self.port = combo(r, PORTS, 6, "normal")
        self.port.pack(side="left", fill="x", expand=True, padx=6)
        self.port.bind("<<ComboboxSelected>>", self.pick_port)
        self.port.bind("<Return>", lambda _: self.find(True))
        self.search = button(r, "Найти", lambda: self.find(True))
        self.search.pack(side="right")
        self.model = combo(side, (), state="normal")
        self.model.pack(fill="x", pady=8)
        row = panel(side)
        row.pack(fill="x")
        button(row, "Проверить ИИ", lambda: self.start("probe"), fg=MINT).pack(side="left", fill="x", expand=True)
        button(row, "Демо", lambda: self.start("demo")).pack(side="right", padx=(6, 0))
        panel(side, EDGE).pack(fill="x", pady=14)
        row = panel(side)
        row.pack(fill="x")
        label(row, "Доступ к окнам", INK, 17, True).pack(side="left")
        button(row, "Обновить", self.refresh, bg=CARD, fg=IRIS).pack(side="right")
        label(side, "Отметьте до пяти окон", DIM, 13).pack(fill="x", pady=(0, 7))
        self.winlist = tk.Listbox(side, height=3, width=12, bg=BG, fg=INK, bd=0, highlightthickness=0,
                                  selectmode="multiple", exportselection=False, font=font(14),
                                  selectbackground="#3e4165", selectforeground=MINT, activestyle="none")
        self.winlist.pack(fill="both", expand=True)
        self.winlist.bind("<<ListboxSelect>>", self.show_window)
        self.selected = label(side, "Доступ пока не выдан", DIM, 12, wraplength=258)
        self.selected.pack(fill="x", pady=(5, 9))
        label(side, "Что видит модель", DIM, 13).pack(fill="x")
        self.vision = combo(side, SIZES)
        self.vision.pack(fill="x", pady=(5, 8))
        settings = panel(side)
        settings.pack(fill="x")
        for i, (name, values, index) in enumerate([("Темп действий", SPEED, 1), ("Лимит шагов", [6, 12, 16, 24, 40, 60], 2)]):
            col = panel(settings)
            col.pack(side="left", fill="x", expand=True, padx=(0 if not i else 6, 0))
            label(col, name, DIM, 13).pack(fill="x", pady=(0, 5))
            box = combo(col, values, 10 if not i else 7)
            box.pack(fill="x")
            box.current(index)
            if i:
                self.limit = box
            else:
                self.speed = box

    def composer(self, right):
        box = panel(right, CARD, 1)
        box.pack(fill="x")
        card = panel(box)
        card.pack(fill="both", expand=True, padx=18, pady=(10, 14))
        heading = panel(card)
        heading.pack(fill="x")
        wave = tk.Canvas(heading, height=68, width=158, highlightthickness=0, bg=CARD)
        wave.pack(side="right", fill="x", expand=True, padx=(18, 0))
        wave.bind("<Configure>", lambda _: art(wave))
        label(heading, "Что сделать?", INK, 26, True).pack(anchor="w", pady=(10, 0))
        label(heading, "Опишите результат и нужное приложение", DIM, 13).pack(anchor="w")
        self.task = tk.Text(card, width=25, height=3, wrap="word", bg=BG, fg=INK, insertbackground=MINT,
                            relief="flat", font=font(16), padx=13, pady=11, undo=True, highlightthickness=1,
                            highlightbackground=EDGE, highlightcolor=IRIS)
        self.task.pack(fill="x", pady=(6, 10))
        self.task.bind("<Control-Return>", lambda _: self.submit())
        modes = panel(card)
        modes.pack(fill="x")
        self.tabs = {}
        for name in MODES:
            b = button(modes, name, lambda n=name: self.set_mode(n))
            b.pack(side="left", padx=(0, 5))
            self.tabs[name] = b
        self.voice = button(modes, "Диктовать", self.listen, fg=MINT)
        self.voice.pack(side="right")
        self.hint = label(card, "", DIM, 13)
        self.hint.pack(fill="x", pady=(8, 0))

    def timeline(self, right):
        actions = panel(right, BG)
        actions.pack(side="bottom", fill="x", pady=(12, 0))
        self.primary = button(actions, "Запустить   ↗", lambda: self.start("live"), bg=MINT, fg=BG)
        self.primary.pack(side="left", fill="x", expand=True)
        self.pause_btn = button(actions, "Пауза", self.pause)
        self.pause_btn.pack(side="left", padx=8)
        self.stop_btn = button(actions, "Стоп", self.stop, bg="#392531", fg=WARN)
        self.stop_btn.pack(side="left")
        box = panel(right, CARD, 1)
        box.pack(fill="both", expand=True, pady=(12, 0))
        row = panel(box)
        row.pack(fill="x", padx=17, pady=(12, 4))
        label(row, "Ход работы", INK, 17, True).pack(side="left")
        label(row, textvariable=self.elapsed, color=IRIS, size=13).pack(side="right")
        self.status = label(box, textvariable=self.state, color=MINT, size=14)
        self.status.pack(fill="x", padx=17, pady=(0, 6))
        self.log = tk.Text(box, width=20, height=3, wrap="word", bg=CARD, fg=INK,
                           relief="flat", bd=0, font=font(14), state="disabled", spacing3=5,
                           highlightthickness=0)
        self.log.tag_configure("time", foreground=DIM)
        self.log.tag_configure("call", foreground=IRIS)
        self.log.tag_configure("result", foreground=MINT)
        self.log.pack(fill="both", expand=True, padx=17, pady=(1, 10))
        self.write("«Демо» покажет учебную задачу без ИИ. «Проверить ИИ» запустит её на вашей модели без доступа к рабочему столу.")

    def write(self, text, tag=""):
        self.log.config(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S") + "    ", "time")
        self.log.insert("end", text + "\n", tag)
        self.log.config(state="disabled")
        self.log.see("end")

    def set_mode(self, name=None):
        if self.session:
            return
        if name:
            self.mode.set(name)
        for key, tab in self.tabs.items():
            active = key == self.mode.get()
            tab.config(bg=IRIS if active else SOFT, fg=BG if active else INK)
        self.hint.config(text={"guide": "Покажу, куда нажать. Мышь и клавиатура останутся у вас.",
                               "review": "Каждый ввод требует F9. Передумали — нажмите F8.",
                               "auto": "Навигация и ввод в Блокноте — автоматически. Прочие действия — по F9."}
                              [MODES[self.mode.get()]])

    def emit(self, kind, value):
        self.queue.put((kind, value))

    def set_key(self):
        if self.session or self.scan_busy:
            return
        try:
            port = int(self.port.get())
            Client(port)
            token = simpledialog.askstring("Локальная авторизация",
                f"Bearer-ключ только для 127.0.0.1:{port}\n"
                "Хранится в памяти до выхода. Оставьте пустым для сброса.",
                parent=self.root, show="*")
            if token is not None:
                Client(port, token=token)
                self.auth = (port, token) if token else None
                self.find(True)
        except Exception as exc:
            self.write(str(exc))

    def find(self, manual=False):
        if self.scan_busy or self.session:
            return
        try:
            port = int(self.port.get())
            Client(port)
        except Exception as exc:
            self.write("Проверьте порт • " + str(exc))
            return
        self.scan_busy = True
        self.connection.set("Поиск сервера…")
        self.search.config(state="disabled")
        ports = list(dict.fromkeys([port, *PORTS]))
        auth = self.auth if self.auth and self.auth[0] == port else None
        threading.Thread(target=lambda: self.emit("ports", (discover(ports, auth=auth), manual)), daemon=True).start()

    def pick_port(self, *_):
        try:
            port = int(self.port.get())
        except ValueError:
            return
        models = self.endpoints.get(port, [])
        self.model.config(values=models)
        self.model.set(models[0] if models else "")
        self.connection.set(f"{PORTS.get(port, 'OpenAI API')}   /   моделей {len(models)}"
                            if port in self.endpoints else "Сервер не найден")

    def refresh(self):
        if self.session:
            return
        if sys.platform != "win32":
            self.selected.config(text="Управление окнами доступно в Windows")
            return
        from . import win
        self.windows = win.windows()
        self.winlist.delete(0, "end")
        for item in self.windows:
            self.winlist.insert("end", "  " + item.label())
        self.show_window()

    def show_window(self, *_):
        ids = self.winlist.curselection()
        if ids:
            self.selected.config(text=f"Окон {len(ids)}  ·  " + self.windows[ids[0]].title[:52])
        else:
            self.selected.config(text="Доступ пока не выдан")

    def listen(self):
        if self.microphone:
            self.microphone.set()
            return
        if self.session and not self.session.paused:
            self.pause()
        self.microphone = stop = threading.Event()
        self.voice.config(text="Завершить")
        self.state.set("Подготовка микрофона…")

        def worker():
            try:
                result = self.dictation.listen(stop, lambda value: self.emit("voice", value))
                self.emit("dictated", (result, None))
            except Exception as exc:
                self.emit("dictated", ("", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def controls(self, active):
        for widget in (self.winlist, self.model, self.port, self.speed, self.limit, self.vision):
            widget.configure(state="disabled" if active else
                             ("readonly" if widget in (self.speed, self.limit, self.vision) else "normal"))
        self.pause_btn.config(state="normal" if active else "disabled")
        self.stop_btn.config(state="normal" if active else "disabled")
        self.primary.config(text="Выполняю…" if active else "Запустить   ↗",
                            state="disabled" if active else "normal",
                            command=lambda: self.start("live"))
        self.task.config(state="disabled" if active else "normal")

    def start(self, kind):
        if self.session or self.microphone:
            return
        try:
            self.sandbox = kind != "live"
            self.pointing = False
            if self.hud:
                self.hud.hide()
            if kind == "demo":
                client = Example()
            else:
                if not self.model.get().strip():
                    raise ValueError("Выберите модель или укажите её ID вручную")
                port = int(self.port.get())
                token = self.auth[1] if self.auth and self.auth[0] == port else ""
                client = Client(port, self.model.get(), token=token)
            if self.sandbox:
                desk, task, windows = Notebook(), GOAL, [PAD]
                options = dict(mode="auto", delay=.1, limit=4)
            else:
                from .desktop import Desktop
                from .overlay import Overlay, Shortcuts
                desk, task = Desktop(), self.task.get("1.0", "end-1c")
                windows = [self.windows[i] for i in self.winlist.curselection()]
                options = dict(mode=MODES[self.mode.get()], vision=SIZES[self.vision.get()],
                               delay=SPEED[self.speed.get()], limit=int(self.limit.get()))
            session = Session(desk, client, task, windows, self.emit, **options)
            if not self.sandbox:
                self.hud = self.hud or Overlay(self.root)
                self.shortcuts = Shortcuts(self.emit)
                self.shortcuts.start()
        except Exception as exc:
            self.state.set("Не удалось начать")
            self.write(str(exc))
            return
        self.session = session
        self.original = self.task.get("1.0", "end-1c")
        self.started = time.monotonic()
        self.ticket = None
        self.elapsed.set("Подготовка")
        self.controls(True)
        self.write({"demo": "Демо без модели · учебный блокнот", "probe": "Проверка ИИ · учебный блокнот",
                    "live": self.mode.get() + " · " + windows[0].label()}[kind], "call")
        if not self.sandbox:
            self.root.iconify()
        threading.Thread(target=session.run, daemon=True).start()

    def submit(self):
        if self.session:
            if self.session.paused:
                self.resume()
        else:
            self.start("live")
        return "break"

    def pause(self):
        if self.session:
            self.session.pause()

    def resume(self):
        if not self.session or not self.session.paused or self.microphone:
            return
        update = self.task.get("1.0", "end-1c").strip()
        if update:
            self.write("Уточнение • " + update[:1200], "call")
        self.controls(True)
        if not self.sandbox:
            self.root.iconify()
            self.session.desktop.first = True
        self.session.resume(update)

    def confirm(self):
        if self.session and self.session.approve(self.ticket):
            self.ticket = None
            self.controls(True)
            if self.hud:
                self.hud.hide()

    def stop(self):
        if self.microphone:
            self.microphone.set()
        if self.session:
            self.state.set("Останавливаю…")
            self.session.stop()
            self.ticket = None
            if self.hud:
                self.hud.hide()

    def close(self):
        self.stop()
        if self.shortcuts:
            self.shortcuts.close()
        self.root.destroy()

    def poll(self):
        try:
            if self.session and not self.sandbox and not self.session.paused:
                frame = self.session.waiting_frame
                if frame is not None:
                    from . import win
                    from .protocol import Changed
                    try:
                        moved = win.cursor() != frame.cursor or win.foreground() != frame.window.handle
                    except Changed:
                        moved = True
                    if moved and self.session.waiting_frame is frame:
                        self.session.pause("Вы сменили окно или переместили мышь. Ожидание ответа прервано.")
            for _ in range(50):
                self.event(*self.queue.get_nowait())
        except Empty:
            pass
        finally:
            self.root.after(35, self.poll)

    def event(self, kind, value):
        if kind == "ports":
            self.scan_busy = False
            self.search.config(state="normal")
            if self.session:
                return
            results, manual = value
            self.endpoints = {port: ids for port, ids, err in results if not err}
            self.port.config(values=list(dict.fromkeys([*self.endpoints, *PORTS])))
            if not manual and self.endpoints:
                self.port.set(next((p for p, ids in self.endpoints.items() if ids), next(iter(self.endpoints))))
            if self.endpoints:
                self.pick_port()
            else:
                self.connection.set("Сервер не найден")
            if manual and results[0][2]:
                self.write(results[0][2])
            if not self.endpoints:
                self.write("Включите локальный сервер, затем нажмите «Найти». Порт можно ввести вручную.")
        elif kind == "voice":
            self.state.set(value[:76])
        elif kind == "dictated":
            self.microphone = None
            self.voice.config(text="Диктовать")
            text, err = value
            self.state.set("Диктовка завершена" if text else "Нет записи")
            if err:
                self.write(err)
            if text:
                self.task.insert("end", (" " if self.task.get("1.0", "end-1c") else "") + text)
        elif not self.session:
            return
        elif kind == "hot":
            key, when = value
            if when < self.started:
                return
            if key == "stop":
                self.stop()
            elif key == "pause":
                self.resume() if self.session.paused else self.pause()
            elif key == "confirm" and self.ticket and when > self.review_time:
                self.confirm()
        elif kind == "timing":
            count, ms = value
            self.elapsed.set(f"Запрос {count}   /   {ms} мс")
        elif kind == "status":
            self.state.set(value[:78])
            if not self.sandbox and not self.session.paused and not self.session.stopped:
                self.hud.display("Re:Astra    ·    " + value[:64] + "\nF8   Пауза      Esc × 2   Стоп")
        elif kind == "log":
            self.write(value)
        elif kind == "review":
            ticket, label_text, pt = value
            if self.session.pending != ticket:
                return
            self.ticket = ticket
            self.state.set("Нужно подтверждение")
            self.write("Разрешить • " + label_text, "call")
            self.primary.config(text="Разрешить один раз", command=self.confirm, state="normal")
            if not self.sandbox:
                self.hud.display("Re:Astra   /   " + self.session.windows[self.session.index].app +
                                 "\n" + label_text + "\n\nF9   Разрешить один раз     F8   Пауза     Esc × 2   Стоп", pt)
            self.review_time = time.monotonic()
        elif kind == "paused":
            self.ticket = None
            if self.hud:
                self.hud.hide()
            self.root.deiconify()
            self.root.lift()
            self.task.config(state="normal")
            self.task.delete("1.0", "end")
            self.task.focus_set()
            self.primary.config(text="Продолжить   ↗", command=self.resume, state="normal")
            self.pause_btn.config(state="disabled")
            self.state.set("Пауза  ·  Введите уточнение или продолжите без него")
            self.write(value, "call")
        elif kind == "point" and not self.sandbox:
            self.pointing = True
            self.hud.display("Re:Astra   /   " + value[0], value[1], 8)
        elif kind == "end":
            if self.shortcuts:
                self.shortcuts.close()
                self.shortcuts = None
            if self.hud and not self.pointing:
                self.hud.hide()
            if self.sandbox and value.startswith("Ответ модели"):
                if self.session.desktop.text == "Привет":
                    value = "Тест пройден • В учебном блокноте написано «Привет»."
                else:
                    value = "Тест не пройден • Текст в учебном блокноте не совпал."
            self.session = self.ticket = None
            self.controls(False)
            self.task.delete("1.0", "end")
            self.task.insert("1.0", self.original)
            self.state.set("Сеанс завершён")
            self.write(value, "result")
            if not self.pointing:
                self.root.deiconify()
                self.root.lift()
