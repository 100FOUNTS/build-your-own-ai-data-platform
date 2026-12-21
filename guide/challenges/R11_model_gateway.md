# Challenge R11 — One gateway for every model

⏱ 5–7 h · Extends **module 6** · Services: Docker Compose, plus Ollama for a manual demo · Check: `make challenge-11`  
**Tools:** LiteLLM Proxy, PostgreSQL, Valkey, OpenAI-compatible HTTP and server-sent events.  
**Mode:** solo, guided or walkthrough — see [modes](../modes.md) · set it with `/mode R11 <mode>`.

## The request

> Voice note from Hina, who runs the plant's internal developer platform. Both Maintenance and
> Reliability want to use the assistant. I can put one model endpoint in the service directory.
> Could you give me one address by Friday? We also need to keep the month-end showback fair.

1. What can each team do, and how will Hina tell them apart?
2. Which failures justify sending the same request to another model?
3. What will go into the logs, and what can the gateway keep in its cache?

<details><summary>Hina's answers at the next stand-up</summary>

Give each team its own virtual key and spending and request limits. Use the small model for ordinary
requests. Try the backup once if the first model times out or returns a server error. Teams use some
of the same manual questions, so one team must never get an answer from the other's cache. Keep
request status visible to the on-call engineer. Keep prompts and credentials out of the logs.

</details>

## What you will build

Configure the LiteLLM proxy in the `llm-gateway` Compose profile with two local OpenAI-compatible
deployments. Provision virtual keys, budgets and rate limits for two teams. Add failure-based fallback,
an exact response cache scoped by team, and streaming on the same chat endpoint. Give the existing
module 6 assistant one setting that selects the proxy for chat. Write an operating and decision note.

## Why this challenge exists

A common endpoint lets teams change models without editing each application. It also gives the
platform team one place to limit spend and see service failures. Requests, credentials and usage now
pass through the same service. If the proxy goes down or mishandles a cache entry, the impact can
reach both teams at once.

LiteLLM's maintainers reported that a compromised release pipeline published version 1.107.0 to PyPI
and the container registries in October 2026. The platform supplies `ghcr.io/berriai/litellm` at
`1.108.26` and pins its multi-platform image index by digest. The version explains the upgrade
intent and the digest fixes the bytes Docker resolves. Review provenance and incident advisories
before changing either. A digest can identify a bad release just as precisely as a good one.
[LiteLLM incident report](https://docs.litellm.ai/blog/security-incident-oct-21-2026) ·
[Pinned release](https://github.com/BerriAI/litellm/releases/tag/v1.108.26) ·
[Image verification](https://www.litellm.ai/security#verify)

## Concepts

- **Virtual key.** A credential issued by the proxy. It is tied to a team, can be rotated separately
  from provider credentials, and can be scoped to particular model aliases.
- **Budget and rate limit.** A budget counts priced usage over time. A rate limit protects capacity
  even for a free model. In this lab, accounting may settle after a response. Once spend reaches the
  team's ceiling, the next request must be blocked before it reaches a model.
- **Small-first routing.** The public alias hides which deployment handles it. Fallback keeps the
  alias available during a provider failure and can increase latency and cost.
- **Exact cache.** Identical model inputs and generation settings in the same authorization scope
  can reuse a response. Scope comes from the authenticated team. The prompt alone is insufficient.
- **Server-sent events (SSE).** The server sends content in successive events and signals when it
  finishes. After delivering a partial answer to the client, the gateway cannot safely replay it
  on another model.
- **Request metadata.** Method, path, status and timing let an operator see what is failing. Raw
  authorization headers, prompt text, model replies and provider credentials stay out of logs.

## The contract

### What the platform gives you

The Compose profile brings up `llm-proxy`, `llm-db` and `llm-cache`. The proxy is published only on
`127.0.0.1:4040` by default. Its database and Valkey are reachable on the Compose network.
Create `gateway/config.yaml`, mounted at `/app/r11/config.yaml`. Put any local policy code under
`gateway/`. If you need an entry point or environment override, put it in
`gateway/compose.gateway.yaml`, which Compose applies after the supplied file. Keep the provided proxy
image, volume mount, profile, service names, internal dependencies and port override working. The
open-source proxy features suffice. No LiteLLM installation in the project Python environment is needed.
The proxy core is MIT, pgvector uses the PostgreSQL License, and Valkey core is BSD 3-Clause.
[LiteLLM license](https://github.com/BerriAI/litellm/blob/v1.108.26/LICENSE) ·
[pgvector license](https://github.com/pgvector/pgvector/blob/v0.8.7/LICENSE) ·
[Valkey licenses](https://github.com/valkey-io/valkey/blob/9.0.6/COPYING)

| Variable passed to the proxy | Meaning |
|---|---|
| `LITELLM_MASTER_KEY`, `LITELLM_SALT_KEY`, `R11_DB_PASSWORD` | Set before startup. Use a master key beginning with `sk-`, a stable salt for this gateway database, and a URL-safe database password. Use environment variables for credentials. |
| `DATABASE_URL`, `REDIS_HOST`, `REDIS_PORT` | Injected by Compose for the proxy's own Postgres and Valkey. Use the proxy database for team and key state. |
| `R11_SMALL_URL`, `R11_LARGE_URL` | Complete upstream API bases ending in `/v1`. The check points them at two separate local stub ports. |
| `R11_SMALL_MODEL`, `R11_LARGE_MODEL` | LiteLLM provider-qualified model names such as `openai/qwen3:0.6b`. The check changes both names. |
| `R11_SMALL_KEY`, `R11_LARGE_KEY` | Separate upstream bearer credentials. Give a dummy string to an unauthenticated local Ollama API. |
| `R11_TIMEOUT` | Per-attempt upstream read timeout in seconds. Default 30, check 2. |
| `R11_PORT` | Optional host port override used by Compose. An empty value asks Docker for a free loopback port. |

### What clients can do

- Call `POST /v1/chat/completions` with an OpenAI-compatible body and a virtual key in
  `Authorization: Bearer …`. `assistant` selects the small model when healthy and can fall back once
  to the other deployment on 5xx or timeout before delivery. `assistant-backup` selects the other
  deployment directly when the key allows it. An upstream 4xx returns a 4xx without a backup call.
  A missing key, an invalid key and a request outside its model scope must reach neither model.
- With the master key, provision teams through `POST /team/new` (`team_alias`, optional `models`,
  `max_budget` and `rpm_limit`) and their virtual keys through `POST /key/generate` (`team_id`
  and `models`). Both limits belong to the team and apply across keys. Observe recorded spend through
  `GET /team/info?team_id=…`. In the lab, price primary input and output tokens at
  `0.000001` USD per token each, and set a higher price for the backup. The check bills a known
  2,000-token completion, waits up to 30 seconds for spend to settle, then tests the stop.
- Exact non-streaming repeats made in succession should return the same completion without reaching
  an upstream a second time. A different team, alias or generation setting must get its own result.
  Authentication and limits still apply to cache hits. Use a finite cache lifetime.
- `stream: true` must deliver SSE content deltas and a finish event, ending in `data: [DONE]`.
  Keep streaming live and avoid caching partial answers.
- Keep a proxy log that identifies the chat route and outcome. Preserve useful logs on both success
  and error. Keep prompt text and every kind of credential out of them. If you retain spend records,
  retain usage and ownership without message bodies.
- Set `LLM_GATEWAY_URL=http://127.0.0.1:4040/v1` and supply `LLM_GATEWAY_API_KEY` as a virtual key.
  The presence of the URL selects the gateway at call time. When the URL is absent, module 6 chat
  still uses Ollama as before. Apply this to `genai.rag.answer` and the faithfulness judge. Keep
  Ollama embeddings, citations and the injectable agent model interface working. Propagate gateway
  errors rather than silently routing around its budgets and permissions.

## Your task

1. Write `gateway/config.yaml`. Bring up the proxy and provision a Maintenance team and a Reliability
   team with different budgets and rate limits. Save the commands and limits in your own note. Keep
   the values of keys in the environment.
2. Configure small-first routing. Use the test's 5xx, timeout and 4xx cases to see which failures
   the pinned release actually handles with fallback. Bound the number of upstream attempts. Add
   a small policy extension if you need to narrow fallback behavior.
3. Price both deployments and check that one team's exhausted budget or rate limit leaves the
   other team able to work. Check that issuing a second key leaves the first team's limits in force.
4. Configure exact caching with an authenticated scope. Send the same request twice with each team
   key. Change a generation option and compare the result. Stream a request and keep the access log
   open through one success and one failure.
5. Route module 6 chat through the selected URL. With the URL unset, repeat a direct Ollama question.
   Confirm the retrieval path and the source evidence still work in both modes.

<details><summary>Run the proxy with local models</summary>

On a lab machine, start two Ollama listeners on host ports 11434 and 11435. On Linux the proxy reaches
them through Docker's host gateway, so check that they listen on a Docker-reachable interface. Start
them in separate terminals. If the desktop Ollama instance owns port 11434, stop it before starting
the first listener. The listeners are for your local development network.

```sh
OLLAMA_HOST=0.0.0.0:11434 ollama serve
OLLAMA_HOST=0.0.0.0:11435 ollama serve
```

In a third terminal, pull the small and large models and start the proxy after writing the config.

```sh
ollama pull qwen3:0.6b
OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3:4b-instruct
export LITELLM_MASTER_KEY="sk-$(openssl rand -hex 24)"
export LITELLM_SALT_KEY="sk-$(openssl rand -hex 24)"
export R11_DB_PASSWORD="$(openssl rand -hex 20)"
export R11_SMALL_KEY=ollama R11_LARGE_KEY=ollama
make up-llm-gateway
```

Reuse the same database password and salt when restarting an existing local gateway. Create the team
and issue its key using the endpoints above, then put that virtual key in `LLM_GATEWAY_API_KEY`.
Try one gateway request with `curl --no-buffer` and a JSON chat body with `stream: true`.
Use `make down-llm-gateway` to stop the three services and keep their database. The check can run
with the Ollama listeners stopped. Its scripted models use little memory.

</details>

## How you will know you are done

`make challenge-11` starts a temporary Compose project on a free port with two scripted models,
its own Postgres volume and cache, and fresh credentials. It records what the backends actually see.
It verifies small-first routing, fallback on 5xx and timeout, no fallback on 4xx, scoped keys, budget
and rate enforcement, cache hits and isolation, streaming, and prompt-free and credential-free
proxy logs. It also runs `genai.rag.answer` against that proxy with a scripted retrieval result.
The check downloads the pinned images on first use. It needs Docker with about 8 GB available and
does not start the other platform profiles or run a real model.

## Deliver it

Write `notes/R11_gateway.md`. Include your team limit table, one small-first and one fallback trace
with timings and upstream call counts, and the cache result for two teams asking the same question.
Record how to rotate a key and roll back the assistant to direct Ollama. Give Hina a short recommendation
on operating this proxy versus buying a managed gateway, and when direct access is simpler. Link the
evidence in the pull request and describe the deployment risk. A reviewer may ask what a technician
sees if the proxy is healthy but its key database is unavailable.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| Two scripted backends on your machine | Multiple serving pools or vendors | Confirm where data is allowed to travel and exercise timeout, rate-limit and data-residency policies per route. |
| One proxy, database and cache | A service shared by several teams | Plan availability, failover and database recovery. Decide how stale limits and missing cache data should behave. |
| Token prices assigned to local models | Provider invoices and capacity budgets | Reconcile logged usage with actual charges and account for in-flight work near a limit. |
| A private developer stack | Self-hosted or managed gateway | Compare policy features, who is on call, support and trace retention. Measure the extra hop and failure domain. |

## Your turn (walkthrough mode)

On your own, issue two keys for one team. Revoke one using LiteLLM's key management API. Show that
the revoked key is denied before reaching the backend, while the other still works under the shared
team budget. Record requests with credentials omitted in `notes/R11_gateway.md`. Run `make challenge-11`
afterwards.

## Comprehension questions

1. Two teams ask an identical question. Which parts of the request and authorization make the cache
   hit safe, and how would a change in model configuration affect the result?
2. Why can a fallback after a timeout be acceptable before the first token, but harmful after the
   first sentence has reached the client?
3. If a team sends ten requests at the same time near its budget, what evidence would show whether
   the gateway has a strict spending cap?
4. What would make one gateway more expensive to operate than giving two applications direct access?

## Hints

<details><summary>Read the request lifecycle</summary>

Map authentication, quota checks, cache lookup and deployment selection. Check where your policy
runs, especially on a cache hit. See [LiteLLM's proxy request lifecycle](https://docs.litellm.ai/docs/proxy/architecture).

</details>
<details><summary>Test errors with evidence from both models</summary>

Record request counts at both endpoints. A success response alone can't tell you whether the
primary was tried first. An error body alone can't tell you whether the backup saw the prompt.

</details>
<details><summary>Prove cache isolation</summary>

Keep the body identical and change only the virtual key. A test with different prompts cannot
detect a cache shared between teams. Use expiry so stale outputs eventually leave the cache.

</details>

## Common traps

- Giving clients the master key or passing a virtual key on to a backend.
- Treating an upstream 429 or validation error as a reason to send the request to another model.
- Using a client-provided team label as cache scope.
- Comparing only the answer text when measuring cache hits. Count actual upstream calls.
- Testing budgets with zero-priced completions or counting requests as dollars.
- Logging request and response bodies while debugging fallback.

## On a real job

A managed gateway can save time on availability, upgrades and provider integrations. Compare its
data-handling terms and the policies you can actually enforce. Self-hosting lets the platform team
control deployment and retention, and puts failover, patching and on-call work on that team. One
application with one local model may be better served by a direct connection. A shared gateway is
another point of failure unless the teams can name the controls it earns its place by enforcing.

Back to the [challenges index](README.md).
