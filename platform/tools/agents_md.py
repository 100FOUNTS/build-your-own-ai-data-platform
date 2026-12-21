"""Regenerate the portable mentor instructions and OpenCode prompts."""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLIENT_PROMPT = Path(".claude/commands/client-plt02.md")
OPENCODE_COMMANDS = Path(".opencode/command")
OPENCODE_CLIENT = OPENCODE_COMMANDS / CLIENT_PROMPT.name


def portable_text(text: str) -> str:
    """Preserve the mentor rules and apply them to the copied client prompt too."""
    return re.sub(r"\bClaude\b(?! Code\b)", "the agent", text).replace(
        f"`{CLIENT_PROMPT.as_posix()}`", f"`{CLIENT_PROMPT.as_posix()}`, `{OPENCODE_CLIENT.as_posix()}`"
    )


def render_agents(root: Path) -> str:
    source = (root / "CLAUDE.md").read_text(encoding="utf-8")
    rules = sorted((root / ".claude/rules").glob("*.md"))
    mentor = source.replace("guide for Claude Code", "guide for coding agents")
    mentor = mentor.replace(
        "Both are blocked in `.claude/settings.json`. ", "Keep both files out of your context. "
    ).replace("Slash commands:", "Mentor prompts:")
    mentor = mentor.replace(
        "a fresh-eyes reviewer subagent reads the work first", "use a fresh-eyes reviewer when available"
    ).replace("you play the client; see the rule above", "use a separate interview session")
    mentor = mentor.replace("(tokens per module)", "(Claude Code tokens per module, if recorded)")

    header = (
        "> Generated from CLAUDE.md by `make agents-md` — edit CLAUDE.md\n\n"
        "In OpenCode, use the slash commands in `.opencode/command/` (for example `/module 5`). "
        "Otherwise, ask the agent to run the `module` prompt with `5`, or name another prompt and its arguments. "
        "The agent should use the matching Markdown body in `.opencode/command/` and treat `$ARGUMENTS` "
        "as the learner's input.\n\n"
        "The client prompt is for a separate interview session that the learner explicitly starts. "
        "Only that session may load the generated client prompt for the role-play. "
        "Keep both copies of the prompt out of all mentoring and review sessions.\n"
    )
    sections = [mentor.rstrip(), *(path.read_text(encoding="utf-8").rstrip() for path in rules)]
    instructions = portable_text("\n\n---\n\n".join(sections))
    instructions = instructions.replace("the `/client-plt02` interview", "the client interview")
    instructions = re.sub(
        r"`/(module|hint|review|why|mode|client-plt02)([^`]*)`", r"the `\1\2` prompt", instructions
    )
    instructions = instructions.replace("## the `module 15` prompt", "## The `module 15` prompt")
    return f"{header}\n{instructions}\n"


def render_command(path: Path) -> bytes:
    source = path.read_text(encoding="utf-8")
    _, metadata, body = source.split("---\n", 2)
    description = next(
        line.removeprefix("description: ")
        for line in metadata.splitlines()
        if line.startswith("description: ")
    )
    body = (
        portable_text(body)
        .replace(
            "Launch the `reviewer` subagent (`.claude/agents/reviewer.md`) with the Agent tool.",
            "If your agent supports an independent subagent, start a read-only reviewer. "
            "Have it use the rubric below, follow the matching module rules and the hidden-file rules "
            "in `AGENTS.md`, and report findings without editing files.",
        )
        .replace(
            "it must come back with an independent view.",
            "it must come back with an independent view. If no independent subagent is available, "
            "review the same materials yourself and say that you reviewed them directly.",
        )
    )
    # A JSON string is a valid YAML scalar, including when the description contains a colon.
    description = json.dumps(portable_text(description), ensure_ascii=False)
    return f"---\ndescription: {description}\n---\n{body}".encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Report missing or stale outputs without writing"
    )
    args = parser.parse_args()

    outputs = {Path("AGENTS.md"): render_agents(ROOT).encode("utf-8")}
    for path in sorted((ROOT / CLIENT_PROMPT.parent).glob("*.md")):
        # The interview prompt is maintained separately from the mentor prompts.
        if path.name != CLIENT_PROMPT.name:
            outputs[OPENCODE_COMMANDS / path.name] = render_command(path)

    stale = False
    for relative_path, content in outputs.items():
        path = ROOT / relative_path
        if path.is_file() and path.read_bytes().replace(b"\r\n", b"\n") == content:
            continue
        if args.check:
            print(f"Out of date: {relative_path}")
            stale = True
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

    if stale:
        print("Run make agents-md to regenerate.")
    return int(stale)


if __name__ == "__main__":
    raise SystemExit(main())
