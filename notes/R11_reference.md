# Reference for R11

The three Compose services live in the learning repository. This folder adds the proxy config,
the policy, and the module 6 chat integration. On the solution branch these files sit at their real paths.

For an isolated reviewer checkout of the starter tree, copy only these reference files temporarily.

```sh
ref=/path/to/a/checkout/of/the/solution/branch   # e.g. git worktree add ../solution solution
mkdir -p gateway genai/evals
cp "$ref"/gateway/{config.yaml,compose.gateway.yaml,gateway_policy.py,start.py} gateway/
cp "$ref"/genai/{chat.py,rag.py} genai/
cp "$ref"/genai/evals/judge.py genai/evals/
make challenge-11 LEARNING=true
```

The brace expansion works in Bash and Zsh. Use a separate worktree to avoid overwriting a learner's
module 6. The scripted check replaces retrieval for the single synthetic RAG question. The optional
`db/migrations/006_rag.sql` provides the default RAG schema for a fresh local database when using
the reference's RAG code with real Ollama. An existing module 6 implementation can keep its own schema,
retrieval and judging prompts and share the transport from `genai/chat.py`.

The router subclass gates LiteLLM's configured fallback. The pinned release's stock policy can
fallback on upstream 4xx responses. The hook scopes the native exact cache to the authenticated
team and bypasses it for streaming. The access log emits a fixed route, status and elapsed time.
The proxy uses its own bookkeeping to charge and limit each team, including across key rotation.

For a demo with Ollama, start the two listeners and set the environment as in the learner guide.
The following creates teams with different limits and prints only the HTTP result from the demo
chat request. Keep the environment and virtual keys in your local shell.

```sh
make up-llm-gateway
proxy=http://127.0.0.1:4040
admin="Authorization: Bearer $LITELLM_MASTER_KEY"

maintenance_id=$(curl -fsS "$proxy/team/new" -H "$admin" -H 'Content-Type: application/json' \
  -d '{"team_alias":"Maintenance","max_budget":0.10,"rpm_limit":6}' | jq -r .team_id)
reliability_id=$(curl -fsS "$proxy/team/new" -H "$admin" -H 'Content-Type: application/json' \
  -d '{"team_alias":"Reliability","max_budget":0.25,"rpm_limit":12}' | jq -r .team_id)

issue_key() {
  jq -n --arg team "$1" '{team_id:$team,models:["assistant","assistant-backup"]}' |
    curl -fsS "$proxy/key/generate" -H "$admin" -H 'Content-Type: application/json' -d @- |
    jq -r .key
}
export LLM_GATEWAY_URL="$proxy/v1"
export LLM_GATEWAY_API_KEY="$(issue_key "$maintenance_id")"
reliability_key="$(issue_key "$reliability_id")"

curl -fsS --no-buffer "$LLM_GATEWAY_URL/chat/completions" \
  -H "Authorization: Bearer $LLM_GATEWAY_API_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"assistant","messages":[{"role":"user","content":"Summarize preventive maintenance in one sentence."}],"stream":true}'
```

To remove only the temporary reviewer copies from an otherwise untouched starter tree:

```sh
rm gateway/{config.yaml,compose.gateway.yaml,gateway_policy.py,start.py}
rm genai/{chat.py,rag.py} genai/evals/judge.py
git status --short
```

The proxy image index was verified with the release workflow's keyless signing identity.

```sh
cosign verify \
  --certificate-identity https://github.com/BerriAI/project-releaser/.github/workflows/release.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/berriai/litellm@sha256:ec551cfe56c7c3366279f0b711afd813ed27c5d190cd23b48160f2d15ced1fdf
```
