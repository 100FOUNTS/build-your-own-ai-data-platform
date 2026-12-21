"""Recommended learning paths by job."""

from dataclasses import dataclass

from catalog import EXERCISES, dependencies

_COMPLETE = "0 1 2 R1 3 R2 R3 R4 4 R5 R6 5 6 R7 R10 R11 7 8 9 10 11 12 13 14 R8 R15 15 21 16 R12 17 R13 18 19 20 R14 R9"
COMPLETE_ORDER = tuple(dict.fromkeys((*_COMPLETE.split(), *EXERCISES)))


@dataclass(frozen=True)
class Role:
    name: str
    build: str
    challenges: str = ""

    @property
    def order(self) -> tuple[str, ...]:
        selected = set((*self.build.split(), *self.challenges.split()))
        return tuple(key for key in COMPLETE_ORDER if key in selected)

    @property
    def borrow(self) -> tuple[str, ...]:
        needed = set().union(*(dependencies(key) for key in self.order))
        return tuple(key for key in COMPLETE_ORDER if key in needed and key not in self.order)


ROLES = {
    "data-engineer": Role("Data engineer", "0 1 2 3 5 10 11 12 14", "R1 R2 R3 R4 R8 R9"),
    "applied-ai": Role("Applied ML / AI", "0 4 5 6 10 16", "R5 R6 R7 R8 R11 R12"),
    "full-stack": Role("Backend / Full-stack", "0 1 7 8 9 10 12 14", "R1 R7 R8 R11"),
    "platform-sre": Role("Platform / DevOps / SRE", "0 8 10 11 12 13 14", "R8 R9"),
    "forward-deployed": Role("Forward-deployed / solutions engineer", "0 1 6 8 12 14 15", "R1 R8"),
    "llm-engineer": Role("ML Engineer (LLMs)", "0 4 5 6 10 16", "R5 R6 R7 R11 R12"),
    "edge-ai": Role("Edge AI / inference engineer", "0 10 16 17", "R7 R13 R14"),
    "data-scientist": Role("Data scientist", "0 4 5 10 18", "R5 R6 R7"),
    "ai-applications": Role("AI engineer (applications)", "0 6 7 10 15 17 21", "R7 R8 R11"),
    "industrial-ai": Role("Industrial AI", "0 1 2 4 14 15 18 19 20", "R1 R6 R14"),
    "agentic-ai": Role("Agentic AI", "0 6 10 15 21", "R7 R10"),
    "ai-solutions-architect": Role("AI Solutions Architect", "0 6 8 11 14 15 18 21", "R8 R9 R15"),
    "ai-platform": Role("AI Platform", "0 5 10 11 12 13 14", "R6 R8 R11"),
    "ml-engineer": Role("ML Engineer", "0 3 4 5 18", "R5 R6"),
    "ai-security": Role("AI Security Engineer", "0 6 8 10 13 15", "R7 R10"),
    "post-training": Role("Foundation Model / Post-Training", "0 16 17", "R12 R13"),
    "ai-infrastructure": Role("AI Infrastructure", "0 10 11 12 13 17", "R9 R11 R13 R14"),
    "all": Role(
        "Everything",
        " ".join(key for key in EXERCISES if not key.startswith("R")),
        " ".join(key for key in EXERCISES if key.startswith("R")),
    ),
}
