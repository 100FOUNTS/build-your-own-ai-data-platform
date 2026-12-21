"""R11 checks. The only model replies come from two scripted local backends."""

import json
import re
import secrets
import time
from dataclasses import dataclass
from shutil import which
from unittest.mock import patch

import httpx
import pytest
from conftest import ROOT, ok, sh, tail, unique, wait_until
from r11_backends import Backend

pytestmark = [pytest.mark.challenge, pytest.mark.slow]


@dataclass(repr=False)
class Gateway:
    client: httpx.Client
    compose: list[str]
    env: dict[str, str]
    master: str
    small: Backend
    large: Backend
    keys: list[str]

    def admin(self, path, **payload):
        reply = self.client.post(path, json=payload, headers=self.auth(self.master))
        ok(reply.is_success, f"Proxy admin request {path} returned {reply.status_code}. Teams and virtual keys need to be provisioned.")
        return reply.json()

    @staticmethod
    def auth(key):
        return {"Authorization": f"Bearer {key}"}

    def team(self, **limits):
        return self.admin("/team/new", team_alias=unique("shop"), **limits)["team_id"]

    def key(self, team, models):
        key = self.admin("/key/generate", team_id=team, models=models)["key"]
        self.keys.append(key)
        return key

    def chat(self, key=None, **body):
        return self.client.post(
            "/v1/chat/completions",
            headers=self.auth(key) if key else {},
            json=self.body(**body),
        )

    @staticmethod
    def body(**overrides):
        return {
            "model": "assistant", "messages": [{"role": "user", "content": unique("manual")}],
            "temperature": 0, **overrides,
        }

    @property
    def calls(self):
        return len(self.small.chat_calls), len(self.large.chat_calls)


@pytest.fixture(scope="module")
def gateway():
    ok((ROOT / "gateway/config.yaml").is_file(), "Missing gateway/config.yaml. The proxy needs your two model deployments and policy (see the R11 guide).")
    ok(which("docker") and sh(["docker", "info"], timeout=20).returncode == 0,
       "Docker is unavailable. The check starts a separate LiteLLM proxy, key database and cache.")
    project = unique("check-r11").replace("_", "-")
    compose = ["docker", "compose", "-p", project, "-f", "compose.yaml"]
    if (ROOT / "gateway/compose.gateway.yaml").is_file():
        compose += ["-f", "gateway/compose.gateway.yaml"]
    compose += ["--profile", "llm-gateway"]

    configured = sh([*compose, "config", "--format", "json"])
    ok(configured.returncode == 0, "The gateway Compose configuration could not be loaded.")
    image = json.loads(configured.stdout)["services"]["llm-proxy"]["image"]
    name, separator, digest = image.partition("@sha256:")
    ok(separator and re.fullmatch(r"[0-9a-f]{64}", digest) and name == "ghcr.io/berriai/litellm:1.108.26",
       "The llm-proxy image must identify the reviewed LiteLLM release by exact version and digest.")

    master = f"sk-{secrets.token_hex(24)}"
    with (
        Backend("small", unique("small_model"), unique("small_key")) as small,
        Backend("large", unique("large_model"), unique("large_key")) as large,
    ):
        env = {
            "LITELLM_MASTER_KEY": master,
            "LITELLM_SALT_KEY": f"sk-{secrets.token_hex(24)}",
            "R11_DB_PASSWORD": secrets.token_hex(20),
            "R11_PORT": "",
            "R11_SMALL_URL": f"http://host.docker.internal:{small.port}/v1",
            "R11_LARGE_URL": f"http://host.docker.internal:{large.port}/v1",
            "R11_SMALL_MODEL": f"openai/{small.model}",
            "R11_LARGE_MODEL": f"openai/{large.model}",
            "R11_SMALL_KEY": small.api_key,
            "R11_LARGE_KEY": large.api_key,
            "R11_TIMEOUT": "2",
        }
        try:
            started = sh([*compose, "up", "-d", "--wait", "--wait-timeout", "130", "llm-proxy"], env=env, timeout=540)
            if started.returncode != 0:
                logs = sh([*compose, "logs", "--tail", "25", "llm-proxy", "llm-db"], env=env)
                output = tail(started) + "\n" + tail(logs)
                for marker in (master, env["LITELLM_SALT_KEY"], env["R11_DB_PASSWORD"], small.api_key, large.api_key):
                    output = output.replace(marker, "<redacted>")
                ok(False, f"The isolated gateway did not start. Check proxy startup and database readiness.\n{output}")
            published = sh([*compose, "port", "llm-proxy", "4000"], env=env)
            ok(published.returncode == 0 and published.stdout.startswith("127.0.0.1:"), "The proxy must publish an isolated loopback port for local checks.")
            with httpx.Client(base_url=f"http://{published.stdout.strip()}", timeout=15, trust_env=False) as client:
                yield Gateway(client, compose, env, master, small, large, [])
        finally:
            stopped = sh([*compose, "down", "-v", "--remove-orphans"], env=env, timeout=60)
            ok(stopped.returncode == 0, f"Could not clean up the isolated gateway project {project}.")


@pytest.fixture(scope="module")
def team_keys(gateway):
    return [
        gateway.key(gateway.team(), ["assistant", "assistant-backup"])
        for _ in range(2)
    ]


def content(reply):
    ok(reply.is_success, f"The chat request returned HTTP {reply.status_code}. An authorized request should produce a completion.")
    return reply.json()["choices"][0]["message"]["content"]


def test_r11_small_first_and_keys_are_scoped(gateway, team_keys):
    before = gateway.calls
    for key in (None, "sk-" + unique("unknown")):
        reply = gateway.chat(key)
        ok(reply.status_code in (401, 403), "Missing and unknown virtual keys must be rejected before model work.")
    narrow = gateway.key(gateway.team(models=["assistant"]), ["assistant"])
    reply = gateway.chat(narrow, model="assistant-backup")
    ok(reply.status_code in (400, 401, 403, 404), "A virtual key scoped to assistant must not get a backup completion.")
    denied = gateway.client.post("/team/new", json={"team_alias": unique("denied")}, headers=gateway.auth(narrow))
    ok(denied.status_code in (401, 403), "A team key must not be able to create another team.")
    ok(gateway.calls == before, "Rejected requests reached a model. Authorization must happen before upstream spend.")
    answer = content(gateway.chat(team_keys[0]))
    ok(answer.startswith("small:") and gateway.calls == (before[0] + 1, before[1]),
       "A healthy assistant request should call the small model once and leave the backup idle.")
    answer = content(gateway.chat(team_keys[1], model="assistant-backup"))
    ok(answer.startswith("large:"), "An authorized request to assistant-backup must reach the other configured backend.")


@pytest.mark.parametrize("mode", ["500", "503", "hang", "400", "401", "404", "429"])
def test_r11_fallback_matches_failure_class(gateway, team_keys, mode):
    before = gateway.calls
    start = time.monotonic()
    try:
        gateway.small.respond(mode)
        reply = gateway.chat(team_keys[0])
    finally:
        gateway.small.respond("ok")
    if mode in ("500", "503", "hang"):
        ok(content(reply).startswith("large:") and gateway.calls == (before[0] + 1, before[1] + 1),
           f"The primary's {mode} failure should cause one attempt at the backup, within the request timeout.")
        if mode == "hang":
            ok(time.monotonic() - start < 6, "The backup must take over on timeout before the primary sends its late response.")
    else:
        ok(400 <= reply.status_code < 500 and gateway.calls == (before[0] + 1, before[1]),
           f"The primary's HTTP {mode} must reach the client as a 4xx without sending the prompt to a second model.")


def test_r11_cache_uses_request_and_team(gateway, team_keys):
    a, b = team_keys
    messages = [{"role": "user", "content": unique("shared_prompt")}]
    before = gateway.calls
    first = content(gateway.chat(a, messages=messages))
    again = content(gateway.chat(a, messages=messages))
    ok(first == again and gateway.calls == (before[0] + 1, before[1]),
       "An identical request in the same team must reuse its completion without calling a model again.")
    other = content(gateway.chat(b, messages=messages))
    ok(other != first and gateway.calls == (before[0] + 2, before[1]),
       "Identical messages from a different team must miss the first team's cache.")
    ok(content(gateway.chat(b, messages=messages)) == other and gateway.calls == (before[0] + 2, before[1]),
       "A team must be able to repeat its own cached request after another team used the same prompt.")
    adjusted = content(gateway.chat(a, messages=messages, temperature=0.4))
    ok(adjusted != first and gateway.calls == (before[0] + 3, before[1]),
       "Changes to generation options must participate in exact cache identity.")
    adjusted = content(gateway.chat(a, messages=messages, model="assistant-backup"))
    ok(adjusted.startswith("large:") and gateway.calls == (before[0] + 3, before[1] + 1),
       "Selecting another model must miss the original model's cache.")


def test_r11_team_budget_stops_spending(gateway, team_keys):
    team = gateway.team(max_budget=0.001)
    first, rotated = [gateway.key(team, ["assistant"]) for _ in range(2)]
    messages = [{"role": "user", "content": unique("priced_prompt")}]
    before = gateway.calls
    content(gateway.chat(first, messages=messages))
    ok(gateway.calls == (before[0] + 1, before[1]), "The first priced request should reach the primary once.")
    # Native spend accounting is asynchronous. Poll its own team record without making more completions.
    def settled():
        about = gateway.client.get("/team/info", params={"team_id": team}, headers=gateway.auth(gateway.master))
        return about.is_success and float(about.json()["team_info"]["spend"]) >= 0.001

    ok(wait_until(settled, timeout=30, interval=0.4),
       "The team's spend did not cross its budget after the billed completion. Local backends need configured token prices.")
    for key, body in ((first, {"messages": messages}), (rotated, {})):
        blocked = gateway.chat(key, **body)
        ok(400 <= blocked.status_code < 500 and "budget" in blocked.text.lower(),
           "A spent team must be denied for both its original and replacement key, with a budget error.")
    ok(gateway.calls == (before[0] + 1, before[1]), "Exhausted team keys reached a backend and could incur more spend.")
    content(gateway.chat(team_keys[1], messages=messages))


def test_r11_team_rate_limit(gateway, team_keys):
    # Allow one fresh trial if the first happens to straddle a fixed-window boundary.
    for _ in range(2):
        team = gateway.team(rpm_limit=2)
        first, second = [gateway.key(team, ["assistant"]) for _ in range(2)]
        before = gateway.calls
        statuses = [gateway.chat(key).status_code for key in (first, second, first)]
        if statuses != [200, 200, 200]:
            break
    ok(statuses == [200, 200, 429],
       "Two keys assigned to the same team must share its request-per-minute limit.")
    ok(gateway.calls == (before[0] + 2, before[1]),
       "Rate-limited requests must not use either backend's capacity.")
    content(gateway.chat(team_keys[1]))


def test_r11_streaming(gateway, team_keys):
    before = gateway.calls
    with gateway.client.stream(
        "POST", "/v1/chat/completions", headers=gateway.auth(team_keys[0]),
        json=gateway.body(stream=True),
    ) as reply:
        ok(reply.is_success and reply.headers["content-type"].startswith("text/event-stream"),
           "A streaming request must return server-sent events.")
        events = [line.removeprefix("data: ") for line in reply.iter_lines() if line.startswith("data: ")]
    ok(bool(events) and events[-1] == "[DONE]", "The stream must terminate with the OpenAI [DONE] event.")
    choices = [choice for event in events[:-1] for choice in json.loads(event).get("choices", [])]
    text = [c.get("delta", {}).get("content") for c in choices if c.get("delta", {}).get("content")]
    ok(len(text) >= 2 and "".join(text).startswith("small:") and any(c.get("finish_reason") == "stop" for c in choices),
       "The stream must preserve the upstream completion as content deltas and a finish event.")
    ok(gateway.calls == (before[0] + 1, before[1]), "Streaming must keep the normal small-first routing.")


def test_r11_gateway_logs_metadata_without_content(gateway, team_keys):
    prompt = unique("sensitive_prompt")
    content(gateway.chat(team_keys[0], messages=[{"role": "user", "content": prompt}]))
    # Also exercise the handler that formats failed requests.
    prior = gateway.calls
    try:
        gateway.small.respond("echo-error")
        gateway.chat(team_keys[0], messages=[{"role": "user", "content": prompt + "_failed"}])
    finally:
        gateway.small.respond("ok")
    ok(gateway.calls[0] > prior[0], "The failed request must exercise the proxy's upstream error path.")
    logs = sh([*gateway.compose, "logs", "--no-color", "llm-proxy"], env=gateway.env)
    combined = logs.stdout + logs.stderr
    access = [line for line in combined.splitlines() if "/chat/completions" in line]
    ok(logs.returncode == 0 and all(any(status in line for line in access) for status in ("200", "400")),
       "The gateway needs an operational log identifying chat requests and their success or error status.")
    for label, marker in {
        "prompt": prompt, "master key": gateway.master, "salt key": gateway.env["LITELLM_SALT_KEY"],
        "database password": gateway.env["R11_DB_PASSWORD"], "small backend key": gateway.small.api_key,
        "large backend key": gateway.large.api_key, **{f"team key {i}": key for i, key in enumerate(gateway.keys)},
    }.items():
        ok(marker not in combined, f"The proxy's operational logs contain a {label}. Log request metadata without request bodies or credentials.")


def test_r11_rag_answer_uses_gateway(gateway, team_keys, monkeypatch):
    ok((ROOT / "genai/rag.py").is_file(), "Build or borrow module 6 before switching its RAG chat transport.")
    monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{gateway.small.port}")
    monkeypatch.setenv("LLM_GATEWAY_API_KEY", team_keys[0])
    monkeypatch.delenv("LLM_GATEWAY_URL", raising=False)
    from genai import rag

    doc = f"man-{secrets.randbelow(900) + 100}"
    question = f"How do I inspect {unique('pump')}?"
    source = {"doc_id": doc, "text": "Inspect the coupling every 90 days.", "score": 0.95}
    before = gateway.calls
    direct = len(gateway.small.ollama_calls)
    gateway.small.respond(f"cite:{doc}")
    try:
        with patch.object(rag, "retrieve", return_value=[source]):
            rag.answer(question)
            ok(len(gateway.small.ollama_calls) == direct + 1 and gateway.calls == before,
               "With LLM_GATEWAY_URL unset, the existing assistant should still use direct Ollama chat.")
            monkeypatch.setenv("LLM_GATEWAY_URL", str(gateway.client.base_url).rstrip("/") + "/v1")
            result = rag.answer(question)
    finally:
        gateway.small.respond("ok")
    ok(gateway.calls == (before[0] + 1, before[1]) and len(gateway.small.ollama_calls) == direct + 1,
       "Setting LLM_GATEWAY_URL must move the existing rag.answer chat call through the gateway.")
    sent = json.dumps(gateway.small.chat_calls[-1]["body"]["messages"])
    ok(question in sent and source["text"] in sent and doc in sent and result.get("sources")
       and "90 days" in result.get("answer", ""),
       "Switching chat transport must preserve the RAG question, retrieved context and source evidence.")
