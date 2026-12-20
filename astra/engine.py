"""One worker per session. Pauses invalidate pending decisions and approvals."""
import threading
import time
from .protocol import Changed, Invalid, messages, needs_review, parse
from .local import LocalError


class Restart(Exception):
    pass


class Cancelled(Exception):
    pass


class Session:
    def __init__(self, desktop, client, task, windows, emit, *, mode="review", vision=0, limit=16, delay=.35):
        self.windows = tuple(windows)
        if not task.strip() or len(task) > 4000 or not 1 <= len(self.windows) <= 5:
            raise ValueError("Введите задачу до 4000 символов и выберите от 1 до 5 окон")
        if mode not in {"auto", "review", "guide"} or vision not in {0, 768, 1152, 1536}:
            raise ValueError("Проверьте режим")
        if not 1 <= limit <= 60 or not 0 <= delay <= 3:
            raise ValueError("Проверьте лимиты")
        self.desktop, self.client, self.task = desktop, client, task.strip()
        self.emit, self.mode, self.vision = emit, mode, vision
        self.limit, self.delay = limit, delay
        self.cv = threading.Condition()
        self.paused = self.stopped = False
        self.pending = None
        self.waiting_frame = None
        self.generation = 0
        self.notes, self.history = [], []
        self.index = self.calls = 0

    def stop(self):
        with self.cv:
            self.stopped = True
            self.pending = None
            self.cv.notify_all()
        self.client.cancel()

    def pause(self, reason="Пауза. Можно уточнить задачу."):
        with self.cv:
            if self.stopped or self.paused:
                return
            self.paused = True
            self.generation += 1
            self.pending = None
            self.emit("paused", reason)
            self.cv.notify_all()
            self.client.cancel()

    def resume(self, update=""):
        with self.cv:
            if self.stopped or not self.paused:
                return
            if update.strip():
                self.notes.append(update.strip()[:1200])
                self.notes = self.notes[-5:]
            self.paused = False
            self.emit("status", "Продолжаю со свежим состоянием окна")
            self.cv.notify_all()

    def approve(self, ticket):
        with self.cv:
            if ticket is not None and ticket == self.pending and not self.paused and not self.stopped:
                self.pending = None
                self.cv.notify_all()
                return True
            return False

    def check(self, version):
        with self.cv:
            if self.stopped:
                raise Cancelled()
            if version != self.generation or self.paused:
                raise Restart()

    def confirm(self, version, label, pt):
        with self.cv:
            self.check(version)
            self.pending = (version, self.calls)
            self.emit("review", (self.pending, label, pt))
            if not self.cv.wait_for(lambda: self.pending is None, 120):
                self.pause("Время подтверждения истекло")
            self.check(version)
            self.emit("status", "Проверяю окно перед действием")

    def decide(self, version, frame):
        correction = ""
        for attempt in range(2):
            self.check(version)
            if self.calls >= self.limit:
                raise LocalError("Достигнут лимит запросов. Задача ещё не подтверждена.")
            self.calls += 1
            self.emit("status", f"Модель выбирает действие  ·  {self.calls} / {self.limit}")
            prompt = messages(self.task, self.notes, self.mode, frame, self.windows, self.history, correction)
            start = time.monotonic()
            try:
                raw = self.client.complete(prompt)
            except Exception:
                self.check(version)
                raise
            self.check(version)
            self.emit("timing", (self.calls, round((time.monotonic() - start)*1000)))
            try:
                action = parse(raw, frame, len(self.windows))
                if self.mode == "guide" and action.op not in {"point", "ask", "done", "wait"}:
                    raise Invalid("В режиме подсказок разрешены только point, ask, done, wait")
                return action
            except Invalid as exc:
                if attempt:
                    raise
                correction = str(exc)
                self.emit("log", "Повтор запроса • " + correction)

    def step(self, version):
        window = self.windows[self.index]
        guard = lambda: self.check(version)
        self.emit("status", "Читаю окно • " + window.label())
        frame = self.desktop.observe(window, self.vision, guard)
        guard()
        self.waiting_frame = frame
        try:
            a = self.decide(version, frame)
        finally:
            self.waiting_frame = None
        label = a.label(frame, self.windows)
        guard()
        if a.op == "ask":
            self.pause(label)
            return
        if a.op in {"done", "point"}:
            self.desktop.verify(frame, a, guard)
            guard()
            if a.op == "point":
                self.emit("point", (label, frame.point(a)))
            return ("Подсказка • " if a.op == "point" else "Ответ модели • ") + label
        if len(self.history) >= 2 and self.history[-2:] == [label, label] and a.op not in {"scroll", "key"}:
            raise LocalError("Модель трижды повторила действие. Остановлено до третьего повтора.")
        if needs_review(self.mode, a, frame):
            self.confirm(version, label, frame.point(a))
        guard()
        if a.op != "wait":
            self.desktop.verify(frame, a, guard)
            guard()
            if a.op == "switch":
                self.index = a.window-1
                self.desktop.activate(self.windows[self.index], guard)
            else:
                self.desktop.perform(frame, a, guard)
        self.history = (self.history + [label])[-6:]
        self.emit("log", label)
        with self.cv:
            self.cv.wait_for(lambda: self.stopped or self.paused or version != self.generation,
                             max(self.delay, .7 if a.op == "wait" else 0))

    def run(self):
        result = "Остановлено"
        try:
            with self.desktop:
                while self.calls < self.limit:
                    with self.cv:
                        self.cv.wait_for(lambda: self.stopped or not self.paused)
                        version = self.generation
                    try:
                        self.check(version)
                        answer = self.step(version)
                        if answer:
                            result = answer
                            break
                    except Restart:
                        continue
                    except Changed as exc:
                        self.pause(str(exc))
                else:
                    result = "Достигнут лимит запросов. Проверьте результат в окне."
        except Cancelled:
            pass
        except (Invalid, LocalError, OSError, RuntimeError) as exc:
            result = "Ошибка • " + str(exc)
        except Exception as exc:
            result = f"Сбой • {type(exc).__name__} • {str(exc)[:240]}"
        finally:
            self.client.cancel()
            self.emit("end", "Остановлено" if self.stopped else result)
        return result
