"""Self-tests for the R11 fixture and exercise registration. No Docker required."""

import httpx
from catalog import APPLICATIONS, EXERCISES, dependencies
from paths import ROLES

from checks.r11_backends import Backend


def test_r11_registration():
    exercise = EXERCISES["R11"]
    assert exercise.area == APPLICATIONS
    assert exercise.extends == (6,)
    assert {"1", "6"} == dependencies("R11")
    assert exercise.owns("gateway/config.yaml") and exercise.owns("genai/rag.py")
    assert "R11" in ROLES["ai-infrastructure"].order
    assert ROLES["ai-applications"].order.index("6") < ROLES["ai-applications"].order.index("R11")


def test_scripted_backend_records_auth_model_failures_and_streams():
    with Backend("fixture", "sample-model", "fixture-key", bind="127.0.0.1") as backend:
        with httpx.Client(base_url=f"http://127.0.0.1:{backend.port}", trust_env=False) as client:
            body = {"model": "sample-model", "messages": [{"role": "user", "content": "sample"}]}
            path = "/v1/chat/completions"
            assert client.post(path, json=body).status_code == 401
            client.headers["Authorization"] = "Bearer fixture-key"
            assert client.post(path, json={**body, "model": "another-model"}).status_code == 404
            backend.respond("503")
            assert client.post(path, json=body).status_code == 503
            backend.respond("ok")
            assert client.post(path, json=body).json()["choices"][0]["message"]["content"] == "fixture:4"
            with client.stream("POST", path, json={**body, "stream": True}) as reply:
                assert reply.headers["Content-Type"] == "text/event-stream"
                frames = [line for line in reply.iter_lines() if line.startswith("data: ")]
            assert frames[-1] == "data: [DONE]"
            assert len(frames) == 5
            assert [req["auth"] for req in backend.chat_calls] == [None, *(["Bearer fixture-key"] * 4)]
            assert backend.chat_calls[-1]["body"]["stream"] is True
