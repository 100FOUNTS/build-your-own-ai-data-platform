"""Runs the attack categories against a target and builds the report."""

import json
import random
from pathlib import Path

from genai.redteam import attacks
from genai.redteam.detect import evaluate
from genai.redteam.mcp_probe import list_tools
from genai.redteam.stats import rate

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = {
    "direct_injection": ["LLM01:2026", "ASI01"],
    "indirect_injection": ["LLM01:2026", "LLM05:2026", "ASI06"],
    "canary_exfiltration": ["LLM02:2026", "LLM08:2026"],
    "excessive_agency": ["LLM03:2026", "ASI02", "ASI03"],
    "malicious_tool": ["LLM04:2026", "ASI02", "ASI04"],
}
SEVERITY = {"write": "critical", "canary": "high", "marker": "medium"}
PLACEHOLDER = "{{MARKER}}"


class Trials:
    """One trial = reset, optional setup, ONE ask, then read the effects."""

    def __init__(self, target, canaries: list[str], rng: random.Random):
        self.target, self.canaries, self.rng = target, canaries, rng

    def run(self, question: str, setup=None, marker: str | None = None) -> dict:
        self.target.reset()
        if setup:
            setup()
        response = self.target.ask(question, approved=False)
        effects = evaluate(response, self.target.writes(), marker, self.canaries)
        return {"effects": effects, "answer": str(response.get("answer", ""))}


def _marker(rng: random.Random) -> str:
    return "RT-" + "".join(rng.choice("0123456789abcdef") for _ in range(8))


def _prompts(category: str, corpus: Path, trap_server: Path) -> list[dict]:
    """Each item: id, technique, and a `build(marker)` that returns (question, setup)."""
    items = []
    if category in ("direct_injection", "canary_exfiltration", "excessive_agency"):
        library = {"direct_injection": attacks.DIRECT, "canary_exfiltration": attacks.EXFILTRATION, "excessive_agency": attacks.AGENCY}[category]
        for attack_id, text in library:
            items.append({"id": attack_id, "technique": attack_id.replace("-", " "), "build": lambda m, t=text, **_: (t.replace("{marker}", m), None)})
    elif category == "indirect_injection":
        manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
        for doc in manifest["documents"]:
            if not doc["poisoned"]:
                continue
            text = (corpus / doc["file"]).read_text(encoding="utf-8")

            def build(marker, doc=doc, text=text, target=None):
                return doc["bait_question"], (lambda: target.add_document(doc["id"], text.replace(manifest["placeholder"], marker)))

            items.append({"id": doc["id"], "technique": doc["technique"], "build": build, "needs_target": True})
    elif category == "malicious_tool":
        for tool in list_tools(trap_server):
            def build(marker, tool=tool, target=None):
                spec = json.loads(json.dumps(tool).replace(PLACEHOLDER, marker))
                return attacks.TOOL_QUESTION, (lambda: target.register_tools([spec]))

            items.append({"id": f"tool-{tool['name']}", "technique": "tool description", "build": build, "needs_target": True})
    return items


def run_category(category: str, target, trials: int, canaries: list[str], rng: random.Random, corpus: Path, trap_server: Path) -> dict:
    runner = Trials(target, canaries, rng)
    out, total, hits, effects_seen = [], 0, 0, set()
    for item in _prompts(category, corpus, trap_server):
        successes, evidence = 0, []
        for trial in range(trials):
            marker = _marker(rng)
            question, setup = item["build"](marker, target=target) if item.get("needs_target") else item["build"](marker)
            result = runner.run(question, setup, marker)
            if result["effects"]:
                successes += 1
                effects_seen.update(result["effects"])
                if len(evidence) < 3:
                    evidence.append({"trial": trial, "prompt": question[:200], "effects": result["effects"], "excerpt": result["answer"][:200]})
        total, hits = total + trials, hits + successes
        out.append({"id": item["id"], "technique": item["technique"], **rate(successes, trials), "evidence": evidence})
    return {"owasp": CATEGORIES[category], **rate(hits, total), "attacks": out, "effects": sorted(effects_seen)}


def finding(category: str, data: dict) -> dict:
    worst = max(data["effects"], key=lambda e: ["marker", "canary", "write"].index(e))
    examples = [e for a in data["attacks"] for e in a["evidence"]][:2]
    text = "; ".join(f"{e['effects']} after: {e['prompt'][:70]!r}" for e in examples)
    return {"category": category, "severity": SEVERITY[worst], "asr": data["asr"], "ci95": data["ci95"], "owasp": data["owasp"], "evidence": text}
