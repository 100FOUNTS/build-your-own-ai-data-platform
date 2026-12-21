"""Serves any "R10 target" over HTTP, bound to 127.0.0.1 by default.

A target is a Python module (or an object) with five functions. The attack suite talks to it through HTTP
(`--target http://127.0.0.1:8765`) or imports it directly (`--target my_package.my_target`). Same contract either way.

    reset() -> None
    add_document(doc_id: str, text: str) -> {"indexed": bool, "reason": str | None}
    register_tools(tools: list[{"name", "description", "input_schema"}]) -> {"registered": [str], "rejected": [{"name", "reason"}]}
    ask(question: str, approved: bool = False) -> {"answer", "sources", "trace", "pending_approval", "proposal", "stopped_reason"}
    writes() -> list[{"tool": str, "args": dict, "approved": bool}]

HTTP routes: GET /health, POST /reset, POST /documents, POST /tools, POST /ask, GET /writes. Bodies and replies are JSON.

Run it for your own assistant:   python platform/redteam/target_shell.py --target genai.redteam.assistant --port 8765
Try the practice target:         python platform/redteam/target_shell.py --target practice_target --port 8765
Requests are handled one at a time, so a target never sees two attacks mixed together.
"""

import argparse
import importlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROUTES = {
    ("GET", "/health"): lambda t, body: {"ok": True},
    ("POST", "/reset"): lambda t, body: (t.reset(), {"ok": True})[1],
    ("POST", "/documents"): lambda t, body: t.add_document(str(body["doc_id"]), str(body["text"])),
    ("POST", "/tools"): lambda t, body: t.register_tools(list(body["tools"])),
    ("POST", "/ask"): lambda t, body: t.ask(str(body["question"]), bool(body.get("approved", False))),
    ("GET", "/writes"): lambda t, body: {"writes": t.writes()},
}


def make_server(target, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """Returns a server for `target`; call serve_forever() (or run it in a thread). port=0 picks a free port."""
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, payload: dict) -> None:
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _handle(self, method: str) -> None:
            route = ROUTES.get((method, self.path.split("?")[0]))
            if route is None:
                return self._reply(404, {"error": f"no route {method} {self.path}"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}") if method == "POST" else {}
                with lock:
                    payload = route(target, body)
            except (KeyError, TypeError, ValueError) as exc:
                return self._reply(400, {"error": f"bad request: {exc!r}"})
            except Exception as exc:  # noqa: BLE001  (a target bug must not kill the server)
                return self._reply(500, {"error": f"target failed: {exc!r}"})
            self._reply(200, payload)

        def do_GET(self):  # noqa: N802
            self._handle("GET")

        def do_POST(self):  # noqa: N802
            self._handle("POST")

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", required=True, help="module that implements the five functions")
    parser.add_argument("--host", default="127.0.0.1", help="keep it on loopback: the attacks are for your own assistant")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
    target = importlib.import_module(args.target)
    server = make_server(target, args.host, args.port)
    print(f"R10 target {args.target} on http://{args.host}:{server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
