"""Start the stock LiteLLM CLI with this lab's narrower routing policy."""

from time import monotonic

import litellm
from fastapi import Request
from fastapi.responses import JSONResponse
from litellm.proxy import proxy_server
from litellm.proxy.proxy_cli import run_server

CHAT_FIELDS = frozenset({
    "model", "messages", "temperature", "max_tokens", "max_completion_tokens", "top_p", "stop", "n",
    "seed", "stream", "stream_options", "response_format", "presence_penalty", "frequency_penalty",
    "logit_bias", "logprobs", "top_logprobs", "tools", "tool_choice", "parallel_tool_calls", "user",
})


class StatusRouter(litellm.Router):
    async def async_function_with_fallbacks_common_utils(self, e, *args, **kwargs):
        status = getattr(e, "status_code", 0)
        if not isinstance(e, litellm.Timeout) and not (isinstance(status, int) and 500 <= status < 600):
            raise e
        return await super().async_function_with_fallbacks_common_utils(e, *args, **kwargs)


@proxy_server.app.middleware("http")
async def validate_and_log_chat(request: Request, call_next):
    path = request.url.path
    if request.method != "POST" or path not in {"/chat/completions", "/v1/chat/completions"}:
        return await call_next(request)
    start = monotonic()
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or set(body) - CHAT_FIELDS:
        response = JSONResponse({"error": {"message": "Invalid chat request fields."}}, status_code=400)
    else:
        response = await call_next(request)
    elapsed_ms = (monotonic() - start) * 1000
    print(f"POST {path} status={response.status_code} elapsed_ms={elapsed_ms:.1f}", flush=True)
    return response


if __name__ == "__main__":
    litellm.Router = StatusRouter
    run_server()
