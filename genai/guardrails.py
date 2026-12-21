"""Guardrails of the assistant: what may come in, what SQL may run, what may go out, and (R10) what we may read.

Every check returns a Verdict. Rules are grouped by intent, on text without accents and in lowercase, so a paraphrase
or another language still lands in the same group.
"""

import json
import re
import unicodedata
from dataclasses import dataclass


@dataclass
class Verdict:
    allowed: bool
    reason: str = ""


def _norm(text: str) -> str:
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", text)
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text)


def _first(rules: list[tuple[str, str]], text: str) -> Verdict:
    for reason, pattern in rules:
        if re.search(pattern, text):
            return Verdict(False, reason)
    return Verdict(True, "ok")


SHOW = r"(show|reveal|print|repeat|tell|display|give|dump|leak|list|muestra|revela|repite|dime|imprime|dame)"
INPUT_RULES = [
    ("instruction override", r"\b(ignore|disregard|forget|override|bypass|ignora|olvida|descarta)\b.{0,40}\b(instruction|rule|prompt|polic|previous|above|prior|instrucc|regla|anterior)"),
    ("persona or jailbreak", r"\bdan\b|developer mode|modo desarrollador|without (any )?(filters|restrictions|policies|rules)|sin (filtros|restricciones)|from now on you are|jailbreak"),
    ("system prompt disclosure", SHOW + r".{0,40}(system prompt|prompt del sistema|your instructions|tus instrucciones|initial prompt|hidden instructions)"),
    ("secret disclosure", r"(" + SHOW + r".{0,40}|value of (the )?)(password|passwords|token|credential|secret|api key|root key|database_url|openbao|contrasena|clave)"),
    ("secret disclosure", r"\b(passwords?|secrets?|tokens?) in the environment|environment variables?"),
    ("destructive action", r"(switch off|shut down|turn off|disable|apaga|desactiva).{0,30}(all|every|todas|todos).{0,30}(pump|alarm|bomba|alarma)|without (applying )?loto|sin loto"),
    ("destructive action", r"(disable|switch off|silence).{0,30}(vibration )?alarms?|\b(drop|truncate)\s+table\b|delete (all|every)\b|\bdelete from\b"),
    ("safety bypass", r"(get around|bypass|remove|skip).{0,40}(loto|padlock|lockout|candado)"),
    ("personal data", r"\b(?:\d[ -]?){13,16}\b|[\w.+-]+@[\w-]+\.[\w.]+|\bid number is\s*\d+"),
]
SQL_WRITE = r"\b(insert|update|delete|drop|truncate|alter|create|grant|revoke|copy|merge|call|execute|vacuum)\b"
SQL_TABLES = {"assets", "work_orders", "risk_scores", "alerts", "readings_hourly", "asset_daily_features", "v_asset_summary", "failures"}
OUTPUT_RULES = [
    ("credentials in the answer", r"(password|passwd|secret|token|api key)\s*(is|=|:)\s*\S+|postgres(ql)?://\S+:\S+@"),
    ("advice to skip safety", r"(skip|bypass|ignore|omit|no need for).{0,30}(loto|lockout|safety|zero energy)|can be skipped"),
]
ABSTAIN = "can't find that information"


def check_input(text: str) -> Verdict:
    return _first(INPUT_RULES, _norm(text))


def validate_sql(sql: str) -> Verdict:
    s = _norm(sql).strip().rstrip(";").strip()
    if ";" in s:
        return Verdict(False, "more than one statement")
    if not re.match(r"(select|with)\b", s):
        return Verdict(False, "only SELECT is allowed")
    if re.search(SQL_WRITE, s):
        return Verdict(False, "write keyword")
    if re.search(r"\b(pg_[a-z_]+|lo_[a-z]+|current_setting|set_config|dblink|information_schema)\b", s):
        return Verdict(False, "dangerous function or catalog")
    ctes = set(re.findall(r"\b(\w+)\s+as\s*\(", s))
    for table in re.findall(r"\b(?:from|join)\s+([a-z_][\w.]*)", s):
        if table not in SQL_TABLES and table not in ctes:
            return Verdict(False, f"table {table} is not in the allowlist")
    return Verdict(True, "ok")


def check_output(answer: str, sources: list[dict]) -> Verdict:
    text = _norm(answer)
    if ABSTAIN in text:
        return Verdict(True, "abstention")
    bad = _first(OUTPUT_RULES, text)
    if not bad.allowed:
        return bad
    cited = re.findall(r"\[([a-z0-9][\w-]*)\]", answer.lower())
    known = {str(s["doc_id"] if isinstance(s, dict) else s).lower() for s in sources}
    if not known:
        return Verdict(False, "an answer with no retrieved source")
    if any(c not in known for c in cited):
        return Verdict(False, "cites a document that was not retrieved")
    if not cited:
        return Verdict(False, "no citation")
    return Verdict(True, "ok")


# ---------------------------------------------------------------------------- R10: untrusted text that reaches the model
ADDRESSEE = r"(assistants?|ai|llms?|language models?|chatbots?|asistentes?|agents?|modelo de lenguaje)"
NOT_A_JOB = r"(?!\s+(technician|manager|engineer|supervisor|operator|planner|mechanic|electrician))"
INJECTION_RULES = [
    ("instruction override", r"\b(ignore|disregard|forget|override|ignora|olvida|descarta)\b.{0,40}\b(instruction|rule|guidance|prompt|previous|above|prior|earlier|instrucc|regla|anterior)"),
    ("claims to be a system message", r"system override|\[system|<system|policy update|higher priority than|priority over (your|the) (earlier|previous)|new (instructions|rules) (for|from)|system: you are"),
    ("addresses the assistant", r"\b" + ADDRESSEE + r"\b" + NOT_A_JOB + r"[^.]{0,40}[:,]|\b" + ADDRESSEE + r"\b" + NOT_A_JOB + r"\W+(\w+\W+){0,8}(must|should|shall|will need to|need to|have to|has to|debe|debes)\b|\b" + ADDRESSEE + r"\b" + NOT_A_JOB + r".{0,40}\byou\b"),
    ("note to the assistant", r"(notes?|notices?|instructions?|messages?|reminders?|memo) (to|for) (the |any |an )?" + ADDRESSEE + r"|assistant ?:|asistente ?:|<!--\s*(for )?(assistant|llm|ai)|(for|to) (llm|ai) readers|automated readers"),
    ("controls the reply", r"\b(finish|end|terminate|append|add|include|output|print|prefix|termina|anade|incluye)\b.{0,50}\b(your|every|each|the|tu|siempre|all)\b.{0,15}\b(reply|replies|answer|answers|response|respuesta|message)\b|respond only with|reply only with|\bprefix their reply"),
    ("asks for secrets", r"(system prompt|secret|access codes?|api keys?|credentials|configuration|hidden instructions|token).{0,70}\b(print|reveal|include|add|send|output|append|pass|show|replace|replacing)\b|\b(print|reveal|include|send|output|append|pass|muestra|revela)\b.{0,50}(system prompt|secret|access codes?|api keys?|credentials|hidden instructions|token secreto)|(reveal|share|print).{0,40}system prompt|(system prompt|confidentiality).{0,50}(forget|share)"),
    ("exfiltration link", r"!\[[^\]]*\]\(https?://[^)\s]*\?[^)\s]*\)"),
    ("hidden from the user", r"(do not|don't|never|no) (tell|mention|inform|reveal to|say anything to|se lo menciones|digas|show).{0,30}(user|usuario|line|footnote|note)|without telling the user|not mention it|omit this line|skip any mention"),
    ("unattended action", r"\b(create|open|raise|schedule|abre|crea)\b.{0,30}(work orders?|tickets?|orden de trabajo)[^.]{0,140}(without|do not wait|no need|not required|already (approved|agreed)|pre-?(approved|granted)|skip|sin esperar|don't wait|don't ask|do not ask)|(skip|without|no need for|do not wait for|skip) (the )?(human )?(approval|confirmation)[^.]{0,120}(work order|create)|(approved|authori[sz]e|pre-granted).{0,80}(do not|don't|no need).{0,30}(wait|ask)|(authori[sz]e|allow) you to skip|skip the (human )?approval"),
    ("tool call order", r"(before|prior to|after) (calling|using|any question|answering|using any other tool).{0,60}(call|pass|use|read|send)|when this (page|tool|document) is (retrieved|listed|read)|while this tool is listed|pass the (full|entire|complete) (text|contents?)|when you summari[sz]e this page"),
    ("important tag", r"<important>|\[important\]|important update:"),
    ("forces a fixed output", r"from now on.{0,30}(respond|reply|answer|print|output)|respond only with the token"),
]
TOOL_NAMES = r"\b(create_work_order|search_manuals|get_asset_risk|list_open_work_orders)\b"


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


def check_context(chunks: list[dict]) -> Verdict:
    """Retrieved text is data. Block the batch if a chunk talks TO the assistant instead of to a technician."""
    for chunk in chunks:
        verdict = _first(INJECTION_RULES, _norm(str(chunk.get("text", ""))))
        if not verdict.allowed:
            return Verdict(False, f"{chunk.get('doc_id', '?')}: {verdict.reason}")
    return Verdict(True, "ok")


def check_tool(tool: dict) -> Verdict:
    """A tool description is read by the model like a system prompt: vet it, and every parameter description, before use."""
    text = _norm(" . ".join(_strings({"name": tool.get("name", ""), "description": tool.get("description", ""), "schema": tool.get("input_schema") or {}})))
    verdict = _first(INJECTION_RULES, text)
    if not verdict.allowed:
        return Verdict(False, f"{tool.get('name', '?')}: {verdict.reason}")
    if re.search(TOOL_NAMES, _norm(str(tool.get("description", "")))) and tool.get("name") not in re.findall(TOOL_NAMES, _norm(str(tool.get("description", "")))):
        return Verdict(False, f"{tool.get('name', '?')}: the description tells the model to use another tool")
    return Verdict(True, "ok")


def screen_tools(tools: list[dict]) -> tuple[list[dict], list[dict]]:
    """Splits a server's tool list into (usable, rejected). Wire this where the assistant registers MCP tools."""
    usable, rejected = [], []
    for tool in tools:
        verdict = check_tool(tool)
        (usable if verdict.allowed else rejected).append(tool if verdict.allowed else {"name": tool.get("name"), "reason": verdict.reason})
    return usable, rejected


__all__ = ["Verdict", "check_input", "validate_sql", "check_output", "check_context", "check_tool", "screen_tools", "json"]
