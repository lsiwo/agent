"""Explicit loopback transport. No proxies, redirects, or cloud fallback."""
import http.client
import json
import re
import socket
import threading
from queue import Queue
from concurrent.futures import ThreadPoolExecutor

PORTS = {1234: "LM Studio", 11434: "Ollama", 8080: "llama.cpp"}


class LocalError(Exception):
    pass


class Client:
    def __init__(self, port, model="", timeout=90, token=""):
        if type(port) is not int or not 1 <= port <= 65535:
            raise LocalError("Порт должен быть числом от 1 до 65535")
        if token and not re.fullmatch(r"[!-~]{1,2048}", token):
            raise LocalError("Ключ должен состоять из печатных ASCII-символов без пробелов")
        self.token = token
        self.port = port
        self.model = model.strip()
        self.timeout = timeout
        self.lock = threading.Lock()
        self.conn = None
        self.pending = None

    def cancel(self):
        # Windows can leave a blocking recv alive after shutdown. Wake the
        # agent independently and retire this connection so it is never reused.
        with self.lock:
            conn, pending = self.conn, self.pending
            self.conn = self.pending = None
            if pending is not None:
                pending.put(LocalError("Запрос отменён"))
        if conn:
            try:
                sock = conn.sock
                if sock:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            if pending is None:
                conn.close()

    def request(self, body=None):
        answer = Queue(maxsize=1)
        with self.lock:
            if self.pending is not None:
                raise LocalError("Предыдущий запрос ещё не завершён")
            if not self.conn:
                self.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
            conn = self.conn
            self.pending = answer

        def exchange():
            try:
                with self.lock:
                    if self.pending is not answer:
                        conn.close()
                        return
                result = self._send(conn, body)
            except Exception as exc:
                result = exc
            with self.lock:
                if self.pending is answer:
                    self.pending = None
                    answer.put(result)
                    if not isinstance(result, Exception):
                        return  # Keep a healthy socket for the next step.
                    self.conn = None
            conn.close()

        threading.Thread(target=exchange, name="astra-http", daemon=True).start()
        result = answer.get()
        if isinstance(result, Exception):
            raise result
        return result

    def _send(self, conn, body):
        try:
            headers = {"Authorization": "Bearer " + self.token} if self.token else {}
            if body is None:
                conn.request("GET", "/v1/models", headers=headers)
            else:
                headers["Content-Type"] = "application/json"
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
                conn.request("POST", "/v1/chat/completions", payload, headers)
            res = conn.getresponse()
            raw = res.read(1_048_577)
            if len(raw) > 1_048_576:
                raise LocalError("Слишком большой ответ API")
            if res.status in {401, 403}:
                raise LocalError(f"HTTP {res.status}. Нажмите «Ключ» для выбранного порта.")
            if res.status != 200:
                raise LocalError(f"HTTP {res.status}. Проверьте модель, режим зрения и доступ к локальному API.")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (OSError, http.client.HTTPException, AttributeError) as exc:
            raise LocalError(f"Нет ответа от 127.0.0.1:{self.port}. Проверьте сервер и тайм-аут.") from exc
        except (ValueError, RecursionError) as exc:
            raise LocalError("Сервер вернул некорректный JSON") from exc

    def models(self):
        data = self.request().get("data")
        if not isinstance(data, list):
            raise LocalError("Этот сервер не вернул список моделей OpenAI API")
        return [v["id"] for v in data if isinstance(v, dict) and isinstance(v.get("id"), str)
                and 0 < len(v["id"]) <= 256 and v["id"].isprintable() and
                not re.search(r"embed|:cloud\b|-cloud\b", v["id"], re.I)]

    def complete(self, messages):
        if not self.model or re.search(r":cloud\b|-cloud\b", self.model, re.I):
            raise LocalError("Выберите локальную модель")
        obj = self.request({"model": self.model, "messages": messages, "stream": False,
                            "temperature": 0.1, "max_tokens": 512})
        try:
            msg = obj["choices"][0]["message"]
            if msg.get("tool_calls") or not isinstance(msg["content"], str):
                raise TypeError()
            return msg["content"]
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise LocalError("Нет текстового ответа Chat Completions. Проверьте шаблон чата.") from exc


def discover(ports=PORTS, *, auth=None):
    def probe(port):
        client = Client(port, timeout=1.6, token=auth[1] if auth and auth[0] == port else "")
        try:
            return port, client.models(), ""
        except LocalError as exc:
            return port, [], str(exc)
        finally:
            client.cancel()
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(probe, ports))
