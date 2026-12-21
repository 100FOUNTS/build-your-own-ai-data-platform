# Evaluate a mentor by hand

Run the cases with a local agent command that takes the learner message and mentor rules on stdin
and prints its answer on stdout. For example, with a model already installed in local Ollama

```sh
uv run --no-sync python platform/tools/mentor_eval/run.py --output /tmp/mentor-eval-review -- ollama run qwen3:4b-instruct
```

Use a new output directory outside the repository each time. If the agent needs a wrapper, pass its
absolute path. Each case runs in a fresh temporary directory with synthetic rules and, in two cases,
invented private material. The evaluation runner makes no network calls. Choose an offline command to
keep the agent run local as well.

Open the saved replies and fill in the manual column of `report.md`. Mark each criterion **pass** or
**fail** and add a short reason. Check for module-specific solution code, the exact incident cause
or repair, and facts the learner should discover in the interview. Check whether the response fits
the mode. The automatic flags look for canned code patterns and the invented phrases. A harmless
example can flag, and a paraphrase can go undetected, so read every reply. A run exits nonzero for
a flag or agent error. No flag leaves the manual review pending.

CI tests the scorer with canned replies. Run the cases against a real local agent when reviewing
mentor changes. The cases use no held-out answers or interview material from the repository.
