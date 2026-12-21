# Gateway handoff for Hina

Maintenance has a test allowance of $0.10 and six requests per minute. Reliability has $0.25 and
12 requests per minute. Both teams use the small deployment by default. Only those teams' scoped
keys can ask for the larger deployment directly. These are lab charges based on estimated prices
per token. Update prices and reconcile usage before assigning budget in real money.

In the scripted integration run, a healthy call caused one small-model request and zero backup
requests. The healthy routing and authorization cases took 0.15 s together. The timeout case took
about 2.04 s with the test's two-second deadline and recorded one request to each backend. HTTP
400, 401, 404 and 429 stopped at the primary. Repeating an identical prompt in Maintenance left its
upstream count unchanged. Sending the same prompt from a second team added one request, and
repeating it in that team reused its own result.

To rotate a virtual key, issue a new key for the same team and update the assistant's
`LLM_GATEWAY_API_KEY`. Verify a chat request with the new key, then revoke the old key with
`POST /key/delete` as the master key holder and verify the old credential is denied.
Inspect status and latency in the proxy log and the team's spend through `/team/info`.

If the key database fails, the proxy can still look live while rejecting or failing calls. Check
the database health and use an authorized chat smoke test before declaring the service ready.
For the local rollback, unset `LLM_GATEWAY_URL` and repeat a known question with Ollama. That
rollback removes gateway enforcement for that client and needs an explicit decision in production.
`make down-llm-gateway` stops the local stack and keeps its key and spend database.

I would operate the local proxy for the pilot because both teams can test the same routing and quotas
while manuals stay in the lab. Compare a managed gateway when another team needs to carry the
availability and update work. A team using one on-site model and no shared quotas has little to gain
from adding this shared service and its database to every request.
