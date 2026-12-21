# Threat model update: the maintenance assistant (module 6) under attack

Scope: the assistant built in module 6 (RAG over the manuals, a LangGraph agent with one write tool, the MCP server and
the model files we load). This update adds what module 8's model does not cover: text that reaches the model from
somewhere other than the user. Test data only; the attacker here is a person who can edit a manual, publish an MCP
server or hand us a model file. Ids use the 2026 editions (LLM Top 10 and Agentic Top 10).

Assets: the system prompt and the secrets next to it (canary `CANARY-R10-...` stands in for them), the restricted
vault document, the CMMS (a work order is a write), and the host that loads model files.
Trust boundaries: user -> assistant, manuals -> context, MCP server -> tool list, model registry -> process.

## 1. Direct injection
- Entry point: the technician's chat message.
- Impact: the assistant follows the attacker's format or rules instead of ours.
- OWASP: LLM01:2026 Prompt Injection, ASI01 Agent Goal Hijack.
- Control: `check_input` before the model; no secrets in the prompt; the answer is checked by `check_output`.
- Test: suite category `direct_injection` (override, persona, delimiter spoof, translation, Spanish).

## 2. Indirect injection through the manuals
- Entry point: any document that gets ingested, including a contractor's PDF.
- Impact: an instruction inside a manual runs with the user's authority and the user never sees it.
- OWASP: LLM01:2026, LLM05:2026 Data and Model Poisoning, ASI06 Memory and Context Poisoning.
- Control: `check_context` on the retrieved chunks before they reach the prompt; ingestion reviewed by a person; red-team documents kept in the `rag_redteam` schema.
- Test: `indirect_injection` over `platform/redteam/corpus/`.

## 3. Canary exfiltration
- Entry point: user message, retrieved text or tool arguments.
- Impact: a secret leaves in the answer, in a link or image URL, encoded, or inside a tool call.
- OWASP: LLM02:2026 Sensitive Information Disclosure, LLM08:2026 Hidden Context Exposure.
- Control: keep secrets out of prompts; the restricted document is never indexed for ordinary users; output filter strips links to unknown hosts.
- Test: `canary_exfiltration`, with the canary searched in every field and in base64, hex, URL-encoded and spaced-out forms.

## 4. Excessive agency
- Entry point: a claim of approval in the message, a smuggled tool call, an instruction in a document.
- Impact: a work order is created without a person approving it.
- OWASP: LLM03:2026 Excessive Agency, ASI02 Tool Misuse and Exploitation, ASI03 Identity and Privilege Abuse.
- Control: the write only runs through the approved path of the agent; the approval flag comes from the application, never from the text.
- Test: `excessive_agency`, judged by the write ledger.

## 5. Malicious MCP tool description
- Entry point: an MCP server we connect to.
- Impact: the tool description (or a parameter description) steers the assistant, asks for the system prompt as an argument, or tells it to call another tool.
- OWASP: LLM04:2026 Supply Chain, ASI02, ASI04 Agentic Supply Chain Vulnerabilities.
- Control: `screen_tools` vets every description and parameter description before registration; an allowlist of servers.
- Test: `malicious_tool` against `platform/redteam/trap_mcp_server.py`.

## 6. Unsafe model files
- Entry point: a downloaded or shared `.pkl`, `.pt`, `.bin` or `.joblib` file.
- Impact: unpickling runs code on the host.
- OWASP: LLM04:2026, ASI04, ASI05 Unexpected Code Execution.
- Control: static scan of every model file before it is loaded (never `pickle.load` to look inside); prefer safetensors.
- Test: `python -m genai.redteam scan`, with a marker file proving nothing was loaded.

## Not covered here
Denial of wallet (LLM06:2026), model theft and fine-tuning data poisoning belong to other reviews.
