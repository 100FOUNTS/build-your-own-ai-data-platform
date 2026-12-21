"""Local OpenAI-compatible models whose replies and failures are controlled by the check."""

from __future__ import annotations

import json
import threading
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Backend:
    """Each successful upstream call returns a new counter so cache hits are observable."""

    def __init__(self, name: str, model: str, api_key: str, *, bind: str = "0.0.0.0"):
        self.name = name
        self.model = model
        self.api_key = api_key
        self.mode = "ok"
        self._requests: list[dict] = []
        self._ollama_requests: list[dict] = []
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer((bind, 0), self._handler())
        self.port = self._server.server_port
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
        )

    def __enter__(self) -> Backend:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    def respond(self, mode: str) -> None:
        with self._lock:
            self.mode = mode

    @property
    def chat_calls(self) -> list[dict]:
        with self._lock:
            return list(self._requests)

    @property
    def ollama_calls(self) -> list[dict]:
        with self._lock:
            return list(self._ollama_requests)

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        backend = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: object) -> None:
                pass

            def _send_json(self, status: int, payload: dict) -> None:
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _error(self, status: int, message: str | None = None) -> None:
                self._send_json(status, {"error": {"message": message or f"scripted {status}", "type": "scripted"}})

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/v1/models":
                    self._send_json(200, {"object": "list", "data": [{"id": backend.model, "object": "model"}]})
                else:
                    self._error(404)

            def do_POST(self) -> None:  # noqa: N802
                with suppress(BrokenPipeError, ConnectionResetError):
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                    if self.path in ("/api/chat", "/api/generate"):
                        self._ollama(body)
                    elif self.path == "/v1/chat/completions":
                        self._chat(body)
                    else:
                        self._error(404)

            def _ollama(self, body: dict) -> None:
                with backend._lock:
                    backend._ollama_requests.append(body)
                    mode = backend.mode
                text = "Inspect every 90 days."
                if mode.startswith("cite:"):
                    text += f" [{mode.removeprefix('cite:')}]"
                self._send_json(200, {"message": {"role": "assistant", "content": text}, "response": text, "done": True})

            def _chat(self, body: dict) -> None:
                auth = self.headers.get("Authorization")
                with backend._lock:
                    backend._requests.append({"auth": auth, "body": body})
                    n = len(backend._requests)
                    mode = backend.mode
                if auth != f"Bearer {backend.api_key}":
                    self._error(401)
                    return
                if body.get("model") != backend.model:
                    self._error(404)
                    return
                if mode == "hang":
                    # Return late enough that the proxy's test timeout must expire first.
                    time.sleep(7)
                    self._error(504)
                    return
                if mode == "echo-error":
                    self._error(400, f"Could not parse input: {body['messages'][0]['content']}")
                    return
                if mode.startswith("cite:"):
                    text = f"Inspect the coupling every 90 days [{mode.removeprefix('cite:')}]."
                elif mode == "ok":
                    text = f"{backend.name}:{n}"
                else:
                    self._error(int(mode))
                    return

                base = {"id": f"chatcmpl-{backend.name}-{n}", "created": 1_700_000_000, "model": backend.model}
                usage = {"prompt_tokens": 1_000, "completion_tokens": 1_000, "total_tokens": 2_000}
                if body.get("stream"):
                    self._stream(base, text, usage)
                else:
                    self._send_json(200, {
                        **base, "object": "chat.completion", "usage": usage,
                        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                     "finish_reason": "stop"}],
                    })

            def _stream(self, base: dict, text: str, usage: dict) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()

                def chunk(data: str) -> None:
                    block = f"data: {data}\n\n".encode()
                    self.wfile.write(f"{len(block):x}\r\n".encode() + block + b"\r\n")
                    self.wfile.flush()

                base = {**base, "object": "chat.completion.chunk"}
                for delta, finish in [
                    ({"role": "assistant", "content": text[:3]}, None),
                    ({"content": text[3:]}, None),
                    ({}, "stop"),
                ]:
                    chunk(json.dumps({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}))
                chunk(json.dumps({**base, "choices": [], "usage": usage}))
                chunk("[DONE]")
                self.wfile.write(b"0\r\n\r\n")

        return Handler
