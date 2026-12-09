# Use the exercise with OpenCode or Codex CLI

Run your agent from the repository root so it can pick up `AGENTS.md`. The mentor instructions use the same [learning modes](modes.md), checks, and `learning.json` progress as Claude Code. For example, `make mode N=5 MODE=guided` sets module 5 to guided, `make status N=5` shows your progress, and `make next` suggests one step.

## OpenCode

Install OpenCode, then run `opencode` from the repository root. Choose a model from your configured provider, or use Ollama below. OpenCode loads `AGENTS.md` as project instructions. Each Markdown file in `.opencode/command/` defines a slash command by filename. The command body uses `$ARGUMENTS` for the text you type after the command. This repository uses the supported singular directory name. [OpenCode installation](https://opencode.ai/) · [Custom commands](https://opencode.ai/docs/commands/) · [Project instructions](https://opencode.ai/docs/instructions/)

- `/module 5` starts or resumes module 5. `/hint 5` gives the next hint and `/review 5` reviews your work. Use a challenge ID such as `R5` for a challenge.
- `/why idempotency` explains a concept. `/mode` shows your modes and `/mode 5 solo` changes one.
- For the module 15 interview, start a separate session and type `/client-plt02`. Ask the client questions there and bring your own interview notes back to your mentor session.

Command discovery was verified with OpenCode 1.17.13, including the verbatim client prompt. If your version fails to load that prompt, ask the agent in a separate session to run the `client-plt02` prompt as the interview.

## Codex CLI

Install [Codex CLI](https://developers.openai.com/codex/cli) and run `codex` from the repository root. Codex reads `AGENTS.md` at the start of the session. Ask in plain language, for example “Run the module prompt with 5,” “Run the hint prompt with 5,” or “Run the why prompt with idempotency.” For module 15, start a separate session and ask it to run the `client-plt02` prompt as the interview. [Codex project instructions](https://developers.openai.com/codex/guides/agents-md)

## Free local inference with Ollama

Install and start [Ollama](https://ollama.com/download). Pull a local model with `ollama pull qwen3.5:9b` or `ollama pull gpt-oss:20b`. From the repository root, run `ollama launch opencode` or `ollama launch codex` and select the installed local tag. These local tags have no per-token API charge. [OpenCode setup](https://docs.ollama.com/integrations/opencode) · [Codex CLI setup](https://docs.ollama.com/integrations/codex)

| Approximate total RAM | Model to try | Approximate download and trade-off |
| --- | --- | --- |
| 16 GB | `qwen3.5:9b` (about 9B parameters) | About 7 GB. Start with one module and its required services. [Ollama library](https://ollama.com/library/qwen3.5:9b) |
| 32 GB | `gpt-oss:20b` (about 21B parameters) | About 14 GB. Try the smaller model if Docker and the model compete for memory. [Ollama library](https://ollama.com/library/gpt-oss:20b) |

These are starting estimates. Inference also needs memory for context and runtime overhead, and the OS and Docker services share the machine's memory. Ollama's integration guides call for roughly 64K tokens of context for coding agents, which can be tight on a 16 GB machine. Keep the session focused on one exercise and run only its required services. [Ollama context length guide](https://docs.ollama.com/context-length)

For a headless OpenCode run, replace `<tag>` with an installed model tag. The `--config` flag needs an interactive terminal for model selection.

```sh
ollama launch opencode --model <tag> -- run --command module "0"
```

Below about 9B parameters, don't count on the model to follow the mentor commands. In the live test, `qwen3.5:4b` invented a path and stopped without a mentor message. `qwen3.6:27b` followed `/module 0` and took about 7 minutes on an M4 Max with 36 GB of RAM. `qwen3.5:9b` and `gpt-oss:20b` are untested for this workflow.

OpenCode writes plugin files under `~/.config/opencode`, including `node_modules` and `package.json`. Use the module guide and `make check-N` to verify its advice. An independent fresh-eyes review depends on subagent support and may fall back to a direct review.

The Claude Code token hook does not run here, so these sessions won't add to `make tokens`. The read-denies in `.claude/settings.json` are absent from these workflows. Keep hidden files out of your own reading and the agent's searches. That includes `checks/_heldout.jsonl`, `checks/_plt02_heldout.jsonl`, `checks/plt02_fixtures/`, `platform/plt02/cmms/`, and both copies of `client-plt02.md`. Launch the interview through the prompt and discover the facts by asking the client.

## Regenerate the mentor files

Run `make agents-md` after editing `CLAUDE.md`, `.claude/rules/`, or `.claude/commands/`. Run `uv run python platform/tools/agents_md.py --check` to check for drift without writing files. An exit code of 1 means at least one expected file is missing or needs regeneration.
