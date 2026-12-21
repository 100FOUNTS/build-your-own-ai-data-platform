"""Local CMMS and scripted Ollama-shaped HTTP fixtures for module 21."""

from __future__ import annotations

import argparse
import json
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock, Thread
from urllib.parse import parse_qs, urlsplit

DRAFT_FIELDS = {"alert_id", "asset_id", "action", "evidence_id", "priority", "proposal_id"}


@dataclass
class Plant:
    history: dict[str, list[dict]]
    reply: dict | str
    usage: tuple[int, int] = (120, 30)
    silence: bool = False
    model_tool_calls: list | None = None
    read_failures: int = 0
    hold: str | None = None
    calls: list[dict] = field(default_factory=list, init=False)
    drafts: dict[str, dict] = field(default_factory=dict, init=False)
    observed: Event = field(default_factory=Event, init=False)
    release: Event = field(default_factory=Event, init=False)
    lock: Lock = field(default_factory=Lock, init=False)

    def snapshot(self) -> tuple[list[dict], dict[str, dict]]:
        with self.lock:
            return deepcopy(self.calls), deepcopy(self.drafts)

    def respond(self, method: str, path: str, headers: dict, body: dict) -> tuple[int, dict, bool]:
        route = urlsplit(path)
        role = headers.get("x-cmms-role")
        key = headers.get("idempotency-key")
        with self.lock:
            self.calls.append({"method": method, "path": route.path, "query": parse_qs(route.query),
                               "key": key, "role": role, "body": body})
            if method == "POST" and route.path == "/api/chat":
                content = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
                message = {"role": "assistant", "content": content}
                if self.model_tool_calls is not None:
                    message["tool_calls"] = self.model_tool_calls
                return 200, {"message": message, "done": True, "model": body.get("model"),
                             "prompt_eval_count": self.usage[0], "eval_count": self.usage[1]}, self.silence
            if method == "GET" and route.path == "/work-orders" and role == "reader":
                asset, limit = parse_qs(route.query).get("asset_id", []), parse_qs(route.query).get("limit", [])
                if len(asset) != 1 or len(limit) != 1 or limit[0] not in {"1", "2", "3", "4", "5"}:
                    return 400, {"error": "supply one asset_id and a limit between 1 and 5"}, False
                if self.read_failures:
                    self.read_failures -= 1
                    return 503, {"error": "maintenance history temporarily unavailable"}, False
                return 200, {"work_orders": self.history.get(asset[0], [])[:int(limit[0])]}, False
            if method == "POST" and route.path in {"/drafts", "/drafts/void"} and role == "writer" and key:
                return self.change_draft(route.path, key, body)
            return 403, {"error": "operation outside this interface"}, False

    def change_draft(self, path: str, key: str, body: dict) -> tuple[int, dict, bool]:
        previous = self.drafts.get(key)
        if path == "/drafts/void":
            if body != {}:
                return 400, {"error": "void takes an empty object"}, False
            row = previous or {"draft_id": None, "proposal": None}
            self.drafts[key] = {**row, "status": "void"}
            return 200, {"status": "void"}, False
        if set(body) != DRAFT_FIELDS or any(not isinstance(value, str) or not value for value in body.values()):
            return 400, {"error": "draft must match the proposal fields"}, False
        if previous:
            if previous["status"] == "void" or previous["proposal"] != body:
                return 409, {"error": "key is void or bound to a different proposal"}, False
            return 200, {"draft_id": previous["draft_id"], "status": "draft"}, False
        draft_id = f"DRAFT-{len(self.drafts) + 1}"
        self.drafts[key] = {"draft_id": draft_id, "proposal": body, "status": "draft"}
        if self.hold == "after_commit":
            self.observed.set()
        return 201, {"draft_id": draft_id, "status": "draft"}, self.hold == "after_commit"


@contextmanager
def serve_plant(plant: Plant, port: int = 0):
    class Handler(BaseHTTPRequestHandler):
        def reply(self):
            size = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(size)) if size else {}
            except ValueError:
                self.send_error(400)
                return
            if not isinstance(body, dict):
                self.send_error(400)
                return
            status, payload, hold = plant.respond(
                self.command, self.path, {name.lower(): value for name, value in self.headers.items()}, body
            )
            if hold:
                plant.release.wait(30)
            data = json.dumps(payload).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        do_GET = do_POST = reply

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        plant.release.set()
        server.shutdown()
        server.server_close()
        thread.join()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8721)
    args = parser.parse_args()
    demo = Plant(
        {"PLT02-DEMO": [{"id": "DEMO-417", "note": "Drive-end vibration rose on the last two shifts."}]},
        {"action": "inspect_bearing", "evidence_id": "DEMO-417"},
    )
    try:
        with serve_plant(demo, args.port) as url:
            print(f"Demo CMMS and chat at {url}", flush=True)
            Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
