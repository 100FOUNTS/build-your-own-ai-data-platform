"""Select the module 6 chat transport at call time."""

import os

import httpx


def chat(
    messages: list[dict],
    *,
    temperature: float = 0,
    seed: int | None = None,
    schema: dict | None = None,
) -> str:
    gateway = os.getenv("LLM_GATEWAY_URL")
    if gateway:
        key = os.environ["LLM_GATEWAY_API_KEY"]
        body = {"model": "assistant", "messages": messages, "temperature": temperature, "stream": False}
        if seed is not None:
            body["seed"] = seed
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "structured_reply", "schema": schema, "strict": True},
            }
        reply = httpx.post(
            f"{gateway.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {key}"}, json=body, timeout=90,
        )
        reply.raise_for_status()
        return reply.json()["choices"][0]["message"]["content"]

    model = os.getenv("OLLAMA_CHAT_MODEL", "qwen3:4b-instruct")
    base = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    options = {"temperature": temperature}
    if seed is not None:
        options["seed"] = seed
    body = {"model": model, "messages": messages, "options": options, "stream": False}
    if schema is not None:
        body["format"] = schema
    reply = httpx.post(f"{base.rstrip('/')}/api/chat", json=body, timeout=90)
    reply.raise_for_status()
    return reply.json()["message"]["content"]
