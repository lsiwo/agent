"""Offline desk for the walkthrough and live model probe. Never calls Win32."""
from .protocol import Element, Frame, Window

PAD = Window(1, 0, "notepad.exe", "Учебный блокнот")
GOAL = "В пустое поле введи ровно Привет и проверь результат. Когда там уже написано Привет, верни done."


class Notebook:
    def __init__(self):
        self.text = ""
        self.observations = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def observe(self, window, vision, guard):
        guard()
        self.observations += 1
        return Frame(PAD, (0, 0, 400, 200), "Edit/Заметка", (Element("Edit", "Заметка", 60, 25),), self.text)

    def activate(self, window, guard):
        guard()

    def verify(self, frame, action, guard):
        guard()

    def perform(self, frame, action, guard):
        guard()
        if action.op == "type":
            self.text += action.text
        elif action.op == "key" and action.key == "backspace":
            self.text = self.text[:-1]


class Example:
    def complete(self, prompt):
        import json
        import time
        time.sleep(.36)
        if json.loads(prompt[-1]["content"])["screen"]["visible_text"] == "Привет":
            return '{"op":"done","text":"В учебном блокноте появилось слово «Привет»."}'
        return '{"op":"type","text":"Привет"}'

    def cancel(self):
        pass
