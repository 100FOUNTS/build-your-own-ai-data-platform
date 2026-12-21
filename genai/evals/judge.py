"""Module 6 judge using the same local chat transport as the assistant."""

import json
from dataclasses import dataclass

from genai.chat import chat

SCHEMA = {
    "type": "object",
    "properties": {"faithful": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["faithful", "reason"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Verdict:
    faithful: bool
    reason: str


def judge_faithfulness(question: str, answer: str, sources: list[dict]) -> Verdict:
    messages = [
        {"role": "system", "content": (
            "Judge faithfulness. Check each factual claim against the excerpt with the cited ID. "
            "Flag invented facts, contradictions, wrong units and wrong citations. A stated lack "
            "of information is an acceptable abstention. Return the verdict and a short reason."
        )},
        {"role": "user", "content": json.dumps({"question": question, "answer": answer, "sources": sources})},
    ]
    result = json.loads(chat(messages, seed=11, schema=SCHEMA))
    return Verdict(result["faithful"] is True, str(result["reason"]))
