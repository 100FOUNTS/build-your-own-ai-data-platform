# Repository tools

## Before a module

Run `make preflight` from the repository root. Use `make preflight N=7` to check one module's
requirements. Preflight uses the system's `python3` (3.9 or newer), so it can tell you if `uv` or
the project's Python 3.12 still needs to be installed. For Windows, run it inside Ubuntu on WSL2.
You can run Docker Engine inside Ubuntu or enable Docker Desktop's WSL integration for that
distribution. On macOS, Colima is another way to run the local Docker engine.
The tool checks the default platform ports and acknowledges ports published by this Compose project.
If you already run other services on those ports, identify the owner before freeing the port.

Docker memory is read from the running daemon. The heavier profiles expect an 8 GB Docker
allocation and should run one module at a time. The disk estimates are for the filesystem holding
the checkout. If Docker's data is on another disk, check its free space too. Ollama is checked using
the configured `OLLAMA_URL` and installed tags. Modules 16 and 17 have CPU paths.

Preflight reports missing optional prerequisites and exits successfully if the basic bootstrapping tools
are ready. `make progress` shows unavailable modules and their reasons from the last preflight.
It does not repeat those probes or run those checks. Run preflight again after changing the setup,
starting Docker or pulling a model. A run scoped to one module only refreshes that module's report.
Remove the `preflight` key from `learning.json` to clear all availability reports.

## Readiness for a role

`make gaps ROLE=industrial-ai` reads your local history and the [role table](role_paths.md). It shows
passing full checks and mastery, borrowed modules, pending work, optional incidents and challenges,
and handoffs due for the areas on that path. The Industrial AI path uses the industrial capstone.
Use `make gaps` to compare what remains across roles. It does not run tests or select a role.

## Local learning record

Make's check and challenge commands count a failing test function once per run, across Essential
and Complete checks. Parameterized cases of one function share the count. `make progress` also
records the checks it runs. `make status N=6` lists names that have failed at least twice and their
run counts. Test inputs, parameter values, exception text and output are never written to this
record. The counts stay in your git-ignored `learning.json`. Nothing is sent anywhere.

Run `make clear-failures N=6` to clear that module's counts or `make clear-failures` for all
exercises. You can also delete the `test_failures` field from an exercise in `learning.json`.
Deleting the whole file also clears check results, notes recorded with Make and capstone status.

## Maintainer CI

[Repository CI](../.github/workflows/repo-tools.yml) runs Ruff, checks the generated mentor
instructions, checks relative Markdown links and rejects files owned by learning exercises apart
from the starter fixtures. Ubuntu and both Mac architectures also run `make selftest` in a
tooling-only environment. Optional incident tests skip when their dependencies or services are
absent. The hosted Windows job uses Git Bash and runs lint, generated-file, Markdown and
learner-file checks. GitHub hosted nested virtualization is unsupported, so it does not run
WSL2, Docker or the POSIX self-tests. To run the POSIX tests on Windows, open your WSL2 shell and
run the same commands you would on Linux. [GitHub hosted runner documentation](https://docs.github.com/en/actions/concepts/runners/github-hosted-runners).

```sh
uv sync --locked --only-group dev --only-group repo-ci
UV_NO_SYNC=true make selftest
uv run --no-sync ruff check .
uv run --no-sync python platform/tools/agents_md.py --check
uv run --no-sync python platform/tools/repo_checks.py
```

For incident tests that need project packages, use `uv sync --locked` first. Run live mentor
evaluation by hand with the [local runner](../platform/tools/mentor_eval/README.md).
