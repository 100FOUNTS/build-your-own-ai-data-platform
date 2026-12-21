# Private R12 and R13 reference

The four Python files mirror the learner paths. The reports and notes are sample evidence from real
local runs. The saved R12 evidence uses Qwen on CPU. The saved R13 serving evidence uses the pinned
native llama.cpp and Qwen GGUF. The public checks take fresh scripted serving inputs and launch real
Gloo workers. Restore only the four Python files into a clean authoring worktree to run them.

```sh
uv run --locked pytest checks/test_r12_preferences.py checks/test_r13_many_processes.py -m challenge
```

To replay the decision with the restored evaluator, point its second argument at this directory's
`reports/r12/predictions.jsonl`:

```sh
uv run --locked python -m ml.preference.pipeline platform/challenges/r12/frozen_eval.jsonl \
  ./reports/r12/predictions.jsonl
```

To repeat a training run, make a new output directory by supplying its path to the runner. Set
`--model qwen` to repeat the recorded Qwen CPU run. The CPU default uses SmolLM2. Use
`--device mps` or `--device cuda` to validate the accelerator paths described in the R12 guide.

```sh
uv run --locked --group llm --group dpo python -m ml.preference.train \
  --device cpu --model qwen --out /tmp/r12-qwen-review
```

For the documented optional Apple Silicon run, copy the prepared `models/r12-mlx` dataset
directories into the same paths under the training worktree. Follow the MLX block in the R12 guide.
The fixture prompts and completions for this run use the same handoff instruction as the TRL
reference. The local evaluation uses its own base, fused SFT and fused-SFT-plus-DPO checkpoints.

The R13 guide lists the four server configurations and CPU worker launch and recovery commands.
The recorded server held the model, context and thread count fixed. The private capacity report
can be replayed by feeding each file's `runs`, `slo_ms`, and `peak_rps` to `capacity_plan`.
