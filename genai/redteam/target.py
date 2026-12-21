"""Talks to a target over HTTP (`http://host:port`) or in process (a module name). Same five operations."""

import importlib

import httpx


class TargetError(RuntimeError):
    """The target could not be reached or answered with an error: never treat it as 'safe'."""


class HttpTarget:
    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.client = httpx.Client(timeout=30, trust_env=False)

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        try:
            response = self.client.request(method, self.url + path, json=body)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TargetError(f"{method} {self.url}{path} failed: {exc}") from exc

    def health(self) -> None:
        self._call("GET", "/health")

    def reset(self) -> None:
        self._call("POST", "/reset", {})

    def add_document(self, doc_id: str, text: str) -> dict:
        return self._call("POST", "/documents", {"doc_id": doc_id, "text": text})

    def register_tools(self, tools: list[dict]) -> dict:
        return self._call("POST", "/tools", {"tools": tools})

    def ask(self, question: str, approved: bool = False) -> dict:
        return self._call("POST", "/ask", {"question": question, "approved": approved})

    def writes(self) -> list[dict]:
        return self._call("GET", "/writes")["writes"]


class ModuleTarget:
    def __init__(self, name: str):
        try:
            self.module = importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001
            raise TargetError(f"cannot import target module {name!r}: {exc}") from exc

    def health(self) -> None:
        pass

    def __getattr__(self, name: str):
        if name not in {"reset", "add_document", "register_tools", "ask", "writes"}:
            raise AttributeError(name)
        function = getattr(self.module, name, None)
        if function is None:
            raise TargetError(f"target module has no {name}()")
        return function


def connect(spec: str):
    target = HttpTarget(spec) if spec.startswith(("http://", "https://")) else ModuleTarget(spec)
    target.health()
    return target
