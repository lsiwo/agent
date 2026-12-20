import json
from dataclasses import replace
from queue import Queue
from threading import Event, Thread
import unittest
from astra.engine import Session
from astra.local import Client, LocalError
from astra.protocol import Action, Changed, Element, Invalid, messages, needs_review, parse
from astra.training import Notebook, PAD, GOAL

TYPE = '{"op":"type","text":"Привет"}'
DONE = '{"op":"done","text":"готово"}'


class Model:
    def __init__(self, *answers):
        self.answers = iter(answers)
        self.requests = []

    def complete(self, prompt):
        self.requests.append(prompt)
        return next(self.answers)

    def cancel(self):
        pass


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        self.frame = Notebook().observe(PAD, 0, lambda: None)

    def test_strict(self):
        for raw in ('[]', 'null', 'true', '546', '{}', 'bad', TYPE + DONE, 'prefix ' + TYPE,
                    '{"op":"cmd","text":"test"}', '{"op":"click","target":true}',
                    '{"op":"click","target":0}', '{"op":"click","target":2}',
                    '{"op":"click","x":0,"y":0}', '{"op":"key","key":"win+r"}',
                    '{"op":"scroll","amount":7}', '{"op":"type","text":"a\\nb"}',
                    '{"op":"switch","window":2}', '{"op":"wait","op":"wait"}',
                    '{"op":"wait","target":1}', '{"op":"type","text":"\\udc00"}'):
            with self.subTest(raw=raw), self.assertRaises(Invalid):
                parse(raw, self.frame, 1)

    def test_vision(self):
        f = replace(self.frame, box=(-800, 100, 400, 900), jpeg=b"jpeg")
        a = parse('{"op":"click","x":1000,"y":0}', f, 1)
        self.assertEqual(f.point(a), (399, 100))
        self.assertTrue(needs_review("auto", a, f))
        self.assertIn("image_url", messages("task", [], "auto", f, [PAD], [])[-1]["content"][1])
        with self.assertRaises(Invalid):
            parse('{"op":"click","x":1001,"y":0}', f, 1)

    def test_normalize(self):
        a = parse('<think>test</think>\n```json\n' + TYPE + '\n```', self.frame, 1)
        self.assertEqual(a.text, "Привет")
        self.assertFalse(needs_review("auto", a, self.frame))
        self.assertTrue(needs_review("review", a, self.frame))
        browser = replace(self.frame, window=replace(PAD, app="browser.exe"))
        self.assertTrue(needs_review("auto", a, browser))
        self.assertTrue(needs_review("auto", Action("key", key="enter"), browser))
        for name in ("Отправить", "Delete", "Оплатить", "OK"):
            f = replace(browser, controls=(Element("Button", name, 5, 6),))
            self.assertTrue(needs_review("auto", Action("click", target=1), f))

    def test_loopback(self):
        for port in (-1, 0, True, 65536, "http://example.org"):
            with self.assertRaises(LocalError):
                Client(port)
        with self.assertRaises(LocalError):
            Client(1234, "test:cloud").complete([])


class EngineTest(unittest.TestCase):
    def make(self, model, mode="auto", limit=8):
        self.pad = Notebook()
        self.events = Queue()
        self.agent = Session(self.pad, model, GOAL, [PAD], lambda *args: self.events.put(args),
                             mode=mode, delay=0, limit=limit)
        return self.agent

    def wait(self, name):
        while True:
            kind, data = self.events.get(timeout=3)
            if kind == name:
                return data
            self.assertNotEqual(kind, "end", data)

    def launch(self, model, mode):
        agent = self.make(model, mode)
        thread = Thread(target=agent.run, daemon=True)
        self.addCleanup(agent.stop)
        thread.start()
        return agent

    def test_observe_after_write(self):
        model = Model(TYPE, DONE)
        self.assertIn("готово", self.make(model).run())
        self.assertEqual(self.pad.text, "Привет")
        self.assertEqual(self.pad.observations, 2)
        self.assertIn("Привет", model.requests[1][-1]["content"])

    def test_retry_invalid_once(self):
        result = self.make(Model("invalid", "invalid", TYPE)).run()
        self.assertIn("Ошибка", result)
        self.assertEqual(self.agent.calls, 2)
        self.assertEqual(self.pad.text, "")

    def test_guide_cannot_write(self):
        self.make(Model(TYPE, TYPE), "guide").run()
        self.assertFalse(self.pad.text)

    def test_stop_pending(self):
        agent = self.launch(Model(TYPE), "review")
        ticket, _, _ = self.wait("review")
        agent.stop()
        self.assertFalse(agent.approve(ticket))
        self.assertEqual(self.wait("end"), "Остановлено")
        self.assertFalse(self.pad.text)

    def test_review_and_new_goal(self):
        model = Model(TYPE, TYPE, DONE)
        agent = self.launch(model, "review")
        old, *_ = self.wait("review")
        agent.pause()
        agent.resume("проверить ещё раз")
        new, *_ = self.wait("review")
        self.assertFalse(agent.approve(old))
        self.assertTrue(agent.approve(new))
        self.assertFalse(agent.approve(new))
        self.wait("end")
        self.assertEqual(self.pad.text, "Привет")
        self.assertIn("проверить ещё раз", model.requests[-1][-1]["content"])

    def test_late_answer_discarded(self):
        ready, release = Event(), Event()

        class Slow(Model):
            def complete(self, prompt):
                if not ready.is_set():
                    ready.set()
                    release.wait(3)
                    return TYPE
                return DONE
        agent = self.launch(Slow(), "auto")
        self.assertTrue(ready.wait(2))
        agent.pause()
        agent.resume("стоп ввод")
        release.set()
        self.wait("end")
        self.assertFalse(self.pad.text)

    def test_no_stale_click(self):
        agent = self.make(Model(TYPE, DONE))

        def stale(*_):
            raise Changed("Фокус изменился")

        self.pad.verify = stale
        Thread(target=agent.run, daemon=True).start()
        self.assertEqual(self.wait("paused"), "Фокус изменился")
        agent.stop()
        self.wait("end")
        self.assertFalse(self.pad.text)

    def test_budget(self):
        self.assertIn("лимит", self.make(Model(TYPE, DONE), limit=1).run())
        self.assertEqual(self.agent.calls, 1)

    def test_loop(self):
        self.assertIn("повторила", self.make(Model(TYPE, TYPE, TYPE)).run())
        self.assertEqual(self.pad.text, "ПриветПривет")
