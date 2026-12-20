from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from astra.engine import Session
from astra.local import Client, discover, LocalError
from astra.training import PAD, Notebook, GOAL
from tests.test_core import TYPE, DONE


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, body):
        raw = json.dumps(body).encode()
        self.send_response(self.server.code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.paths.append(self.path)
        self.server.authorization = self.headers.get("Authorization")
        self.reply({"data": [{"id": name} for name in ("mock", "foo:cloud", "embedding")]})

    def do_POST(self):
        self.server.paths.append(self.path)
        self.server.authorization = self.headers.get("Authorization")
        data = json.loads(self.rfile.read(int(self.headers['content-length'])))
        if hasattr(self.server, "received"):
            self.server.received.set()
            self.server.release.wait(3)
            return
        state = json.loads(data["messages"][-1]["content"])
        reply = DONE if state["screen"]["visible_text"] == "Привет" else TYPE
        self.reply({"choices": [{"message": {"content": reply}}]})


class HTTPTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.paths = []
        self.server.code = 200
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(.03,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_full_loop(self):
        self.assertEqual(discover([self.port]), [(self.port, ["mock"], "")])
        pad = Notebook()
        result = Session(pad, Client(self.port, "mock"), GOAL, [PAD], lambda *_: None,
                         mode="auto", delay=0).run()
        self.assertIn("готово", result)
        self.assertEqual(self.server.paths, ["/v1/models"] + 2 * ["/v1/chat/completions"])
        self.assertEqual(pad.text, "Привет")

    def test_no_redirect(self):
        self.server.code = 302
        client = Client(self.port, "mock")
        self.addCleanup(client.cancel)
        with self.assertRaises(LocalError):
            client.models()
        self.assertEqual(self.server.paths, ["/v1/models"])

    def test_scoped_bearer(self):
        discover([self.port], auth=(self.port + 1, "dummy"))
        self.assertIsNone(self.server.authorization)
        discover([self.port], auth=(self.port, "dummy"))
        self.assertEqual(self.server.authorization, "Bearer dummy")
        with self.assertRaises(LocalError):
            Client(self.port, token="bad\nheader")

    def test_stop_aborts_inflight_http(self):
        self.server.received = threading.Event()
        self.server.release = threading.Event()
        self.addCleanup(self.server.release.set)
        pad = Notebook()
        events = []
        agent = Session(pad, Client(self.port, "mock"), GOAL, [PAD],
                        lambda *event: events.append(event), mode="auto")
        worker = threading.Thread(target=agent.run, daemon=True)
        worker.start()
        self.assertTrue(self.server.received.wait(3))
        self.assertIsNotNone(agent.waiting_frame)
        agent.stop()
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertIsNone(agent.waiting_frame)
        self.assertEqual(events[-1], ("end", "Остановлено"))
        self.assertEqual(pad.text, "")

    def test_interrupted_transport_does_not_close_next_request(self):
        self.server.received = threading.Event()
        self.server.release = threading.Event()
        self.addCleanup(self.server.release.set)
        client = Client(self.port, "mock")
        self.addCleanup(client.cancel)
        errors = []

        def exchange():
            try:
                client.complete([])
            except LocalError as exc:
                errors.append(str(exc))

        worker = threading.Thread(target=exchange, daemon=True)
        worker.start()
        self.assertTrue(self.server.received.wait(3))
        client.cancel()
        worker.join(timeout=1)
        self.assertEqual(errors, ["Запрос отменён"])
        self.assertEqual(client.models(), ["mock"])
        self.server.release.set()
        self.assertEqual(client.models(), ["mock"])
