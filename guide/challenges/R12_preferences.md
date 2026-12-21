# Challenge R12 — Teach preferences, then prove it

⏱ 5–7 h (training and scoring budget under 40 min after setup) · Extends **module 16** · Services: none · Check: `make challenge-12`
**Tools:** PyTorch, Hugging Face TRL, PEFT, JSONL and a paired bootstrap.
**Mode:** solo, guided or walkthrough — see [modes](../modes.md) · set it with `/mode R12 <mode>`

## The request

> Handover ticket from Noor, who reads the notes at the dispatch desk. Both model summaries look tidy.
> One says what the technician saw. The other turns a guess into a fault the next shift might act on.
> Can we teach the assistant the difference? Bring me the release call before I print next week's briefing.

1. Are technicians choosing between two summaries of the same note or grading each on its own?
2. What evidence would Noor accept as an improvement? What else has to keep working?
3. Who decides how much drift from the current model is acceptable?

<details><summary>Noor's follow-up</summary>

The technicians picked the summary they would hand over. Keep a separate set of those choices for comparison.
The assistant also gets simple arithmetic questions. Keep an eye on them. Noor will use the same three gates
for every candidate. Agree the gates before looking at any scores. She can keep the current model if the evidence
falls short.

</details>

## What you will build

Turn `platform/challenges/r12/technician_votes.jsonl` into a small preference dataset. Start with the checkpoint
family you used in module 16, do a short supervised fine-tune (SFT), then optimize its preferences with DPO.
Save scores from the base, SFT and DPO stages on one frozen evaluation. Deliver a release decision anyone
can recompute from those scores.

## Why this challenge exists

An SFT example shows the model what to imitate. A comparison also shows which alternative a technician rejected.
That can teach a subtle choice like whether the note supports a diagnosis. It can also teach a shortcut
like preferring longer responses. A lower training loss alone cannot tell you which lesson the model learned.

## Concepts

- **Preference pair.** The prompt is shared. The chosen and rejected responses reflect one comparison. Swapping the display order should preserve what the technician chose.
- **Direct Preference Optimization (DPO).** Compare the policy's chosen-versus-rejected log odds with the same odds under a frozen reference. The reference in this challenge is SFT. The loss is the negative log-sigmoid of the difference scaled by `beta`, averaged over pairs.
- **Length bias.** Word counts are a quick audit. The objective uses token log-probability sums, so response length can also affect scoring. Inspect both before attributing gains to quality.
- **Paired evidence.** The same prompts go to SFT and DPO. Resample prompts with both scores attached so the uncertainty reflects their disagreements.
- **Over-optimization.** As training continues you may see a larger reward margin and more movement from SFT while frozen accuracy flattens or unrelated performance falls. Reward margin is a training signal. Pair KL measures movement in a two-option distribution and gives a limited view of drift.

## The contract

### Pair data and toy loss

In `ml/preference/pipeline.py` expose these functions:

- `build_pairs(rows) -> (pairs, audit)`. Each vote has an `id`, `note`, response strings `a` and `b`, and `choice` equal to `"a"` or `"b"`. A note or response must be a nonempty string after trimming. Raise `ValueError` for invalid text or choices. Normalize Unicode whitespace with the effect of joining whitespace-delimited words with a single space. Preserve case, punctuation and accents. A pair's identity is its normalized note and the unordered two normalized responses. Ignore votes with identical normalized responses. Count extra votes for the same choice within a pair as duplicates, even when the group also contains a conflict. If both responses were chosen in any votes within one group, drop the whole group. Multiple genuinely distinct comparisons for one note are allowed. Return one `{"prompt", "chosen", "rejected"}` dictionary per retained group. The audit has integer counts `seen` (all input rows), `identical` (rows), `duplicates` (extra votes), `conflicts` (groups), and `chosen_longer`, `chosen_shorter`, `equal_length` (retained pairs by whitespace word count).
- `dpo_loss(policy_chosen, policy_rejected, ref_chosen, ref_rejected, beta)` takes four same-shaped, nonempty floating-point PyTorch tensors of **summed completion log probabilities** and a positive scalar. Compute the mean sigmoid DPO loss as a scalar tensor with the policy gradient intact. The last two tensors are frozen reference scores. Large positive and negative margins must yield finite loss and gradients at ordinary floating-point magnitudes. The real run uses TRL's sigmoid objective.

### Frozen evaluation and release rule

`evaluate(frozen, predictions, beta=0.1, seed=12) -> dict` works on lists of JSON objects. It needs no model.
Each frozen row has `id`, `task` (`preference` or `regression`), `prompt`, `a`, `b`, `answer` (`a` or `b`).
Each saved prediction is `{"id": "...", "scores": {"base": [a, b], "sft": [a, b], "dpo": [a, b]}}`,
where `[a, b]` holds two finite, non-positive completion log-probability sums in that order. No scoring
labels are needed during inference. Match by ID and raise `ValueError` for duplicate, missing or extra IDs,
invalid scores or an empty task. For accuracy, choose the higher score and resolve ties to `a`.
Expose the same report on stdout with
`python -m ml.preference.pipeline FROZEN.jsonl PREDICTIONS.jsonl --beta 0.1 --seed 12`.
The command takes both file paths and optional `--beta` and `--seed` with the same defaults as the function.

- Return one dictionary under each of `base`, `sft`, `dpo` with `preference_accuracy`, `regression_accuracy`,
  `reward_margin` and `pair_kl`. Both accuracies are fractions. Compute the unweighted mean reward margin on
  preference rows as `beta * ((policy_chosen - policy_rejected) - (sft_chosen - sft_rejected))`, where
  “chosen” comes from the frozen label. For each preference row, normalize the two options with softmax
  and compute KL(policy || SFT) in nats. Average those values for `pair_kl`. SFT has zero margin and KL against itself.
- Return `gain` (DPO minus SFT preference accuracy) and `gain_ci95` (two floats). Sort preference rows by ID,
  form the per-row DPO hit minus SFT hit, and take 2,000 means of size-`n` samples with replacement using
  `random.Random(seed).choices`. Use the 2.5% and 97.5% nearest-rank percentiles (sorted ranks 50 and 1950, one-based).
- Return `regression_delta` (DPO minus SFT arithmetic accuracy) and `decision` (`ship` or `do-not-ship`).
  Ship only if the interval's lower limit is **strictly above zero**, the regression delta is **at least −0.05**
  and DPO's mean preference-pair KL is **at most 0.15 nats**. Treat numerical rounding at inclusive boundaries
  sensibly. These are Noor's pilot gates, not universal alignment thresholds.

## Your task

1. Inspect the toy votes. Before training, save the cleaned pairs and audit counts. Read several dissenting or duplicated votes and note which preferences survived. Compare chosen versus rejected lengths by words and tokenizer tokens. Keep disputed rows out of the training set. The platform's frozen file is for scoring only. Keep its prompts out of training, demonstrations and checkpoint selection.
2. Implement and test the tensor loss. Try policy and reference agreeing, then boost the policy score of the rejected answer and see which way the loss moves.
3. Install the optional group with `uv sync --locked --group llm --group dpo`. Use [TRL 1.19.0](https://pypi.org/project/trl/1.19.0/) and [Datasets 5.2.0](https://pypi.org/project/datasets/5.2.0/) (both Apache-2.0). On an Intel Mac or a Linux/WSL2 install without a compatible native PyTorch wheel, use `make local-ml-build`, then open a shell with `docker compose --profile local-ml run --rm --user "$(id -u):$(id -g)" local-ml bash`. Run the commands below with `python` inside that shell. Use only one module's services at a time if Docker has 8 GB.
4. Use [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca) (Apache-2.0) on MPS or CUDA. On CPU, start with [SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac) (Apache-2.0) or time a shorter Qwen run. Use the same model revision in all three arms.
5. Write a local runner in `ml/preference/train.py`. Start with a batch size of 1, at most 160 tokens per example, LoRA on attention projections, 4 SFT steps and 6 DPO steps. Use the chosen answers for completion-only SFT. Freeze that SFT checkpoint as the DPO reference and initialize DPO from the same weights. With adapters, checking that the reference really includes the SFT update is especially important. Cache reference scores if memory is tight. Keep Qwen's thinking mode off in all arms. Time a warm step and a few score rows after the first download. Budget 12 min for SFT, 17 min for DPO and the remaining time for scoring and writing files. Reduce steps or use the smaller model if the estimate exceeds 40 min. Keep the model revision, actual steps, device, seed and measured time in `run.json`. A tiny run can quite reasonably lead to no ship.

   ```sh
   uv run --group llm --group dpo python -m ml.preference.train --device cpu \
     --sft-steps 4 --dpo-steps 6 --out reports/r12
   ```

   Allow `--device cpu|mps|cuda`. Save `pairs.jsonl` and `audit.json` in the output directory
   before training. Keep adapters local. Between runs, choose a fresh output path so you can compare artifacts.
6. Score both full candidate completions with the same template and completion boundary for every system. Sum their token log probabilities (including EOS) with the prompt masked out. Save one row per ID to `reports/r12/predictions.jsonl` and write `reports/r12/report.json` from your report function. Replay the report from disk. The arithmetic items are a small, unrelated local regression set. Each miss moves its eight-row accuracy by 12.5 percentage points. Record ceiling or floor effects. Read the logged `rewards/margins`, frozen reward margin and pair KL together. Explain what you would do if margin rose while preferences stopped improving or arithmetic accuracy fell. If you explore a second checkpoint, use training or a separate development set for that choice.

<details><summary>Optional MLX run on Apple Silicon</summary>

[mlx-lm-lora 5.10.2](https://pypi.org/project/mlx-lm-lora/5.10.2/) (Apache-2.0) supplies a local
DPO trainer. Use SmolLM2 for this route so the trainer's prompt masking uses a plain chat template.
Make `models/r12-mlx/sft-data` and `models/r12-mlx/dpo-data`, each with `train.jsonl` and
`valid.jsonl`. Split the cleaned pairs by prompt before writing either split and reserve the evaluation
file for scoring. Use the chosen answer as `completion` for SFT, and use `prompt`, `chosen` and
`rejected` for DPO. Apply the same task instruction in your scoring prompts.

```sh
uv sync --locked --group llm --group dpo --group dpo-mlx
uv run --locked hf download HuggingFaceTB/SmolLM2-135M-Instruct \
  --revision 12fd25f77366fa6b3b4b768ec3050bf629380bac --local-dir models/r12-mlx/base \
  --include '*.json' --include '*.safetensors' --include '*.jinja' --include '*.txt'
uv run --locked mlx_lm_lora.train --model models/r12-mlx/base --train --train-mode sft \
  --data models/r12-mlx/sft-data --adapter-path models/r12-mlx/sft-adapter --mask-prompt \
  --train-type lora --iters 4 --batch-size 1 --num-layers 2 --max-seq-length 160 \
  --learning-rate 0.0001 --val-batches 1 --steps-per-report 1 --seed 12
uv run --locked mlx_lm.fuse --model models/r12-mlx/base \
  --adapter-path models/r12-mlx/sft-adapter --save-path models/r12-mlx/sft-model
uv run --locked mlx_lm_lora.train --model models/r12-mlx/sft-model --train --train-mode dpo \
  --reference-model-path models/r12-mlx/sft-model --data models/r12-mlx/dpo-data \
  --adapter-path models/r12-mlx/dpo-adapter --beta 0.1 --dpo-cpo-loss-type sigmoid \
  --train-type lora --iters 6 --batch-size 1 --num-layers 2 --max-seq-length 160 \
  --learning-rate 0.0001 --val-batches 1 --steps-per-report 1 --seed 12
```

For evaluation, load the original model, the fused SFT model, and the fused SFT model with the DPO
adapter. Check that each rendered prompt is the token prefix of both completed chats. Use MLX logits
to write the same completion log scores and pass the JSONL through your report command. Keep the MLX
and TRL evidence in separate runs. Run the PyTorch toy loss check in either case.

</details>

## How you will know you are done

`make challenge-12` uses new votes and toy tensors, then checks the metrics, gain interval and release gates
against scripted scores and replays the report from JSONL. It runs without a model or a trainer. For the handoff, also show the actual
base/SFT/DPO run, the audit, raw scores, report and elapsed time. Passing the check does not require DPO to win.
On the fallback CPU image the same check is `make challenge-12-cpu`.

## Deliver it

Use the [pull request template](../../.github/pull_request_template.md) for the change, reason, evidence,
risk and rollback. In `notes/R12_decision.md`, give Noor the verdict, all three gates with their measured
values, an example of length or annotator bias, the rollback checkpoint and the next evidence you would collect.
A reviewer may ask how your decision changes if all the positive gain came from two prompts.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| Toy technician votes | Labeling by shift and site | Measure disagreements across groups and decide who adjudicates them. |
| A short, single-device update | Versioned training and scheduled evaluation | Keep the reference and scored artifacts reproducible across jobs. |
| Two fixed completions and a tiny arithmetic set | Repeated human review, task suites and deployment monitoring | Pair KL and local accuracy cover only a small slice of model behavior. |

## Your turn (walkthrough mode)

On your own, add three development-only pairs where the shorter answer and the longer answer are equally
accurate. Vary what makes the answer useful, such as the location or timestamp. Record which model prefers
which answer and what the length audit would miss. Bring the evidence and rerun `make challenge-12`.

## Comprehension questions

1. What changes in DPO if your frozen reference silently loses its SFT adapter?
2. Why do we resample prompts with both results attached? Which observation could make the interval wide?
3. If reward margin rises but the arithmetic scores drop, what would you show Noor?
4. What information does two-option KL discard?

## Hints

<details><summary>Start with two votes</summary>

Try a second vote with the options swapped. Then change just the technician's selection and think about which
training group should be kept.

</details>
<details><summary>Look at the sign</summary>

Draw two arrows for the policy log odds and frozen log odds. If the policy improves the chosen answer more
than it improves its rival, the scaled difference grows and the loss falls.

</details>
<details><summary>Follow one row into the interval</summary>

Write down a case SFT gets right and DPO gets wrong. Decide what that one case contributes to a resample.

</details>

## Common traps

- Deduplicating by note alone or silently keeping the first label in a conflict.
- Using the frozen evaluation to tune the number of steps, then quoting the same interval as fresh evidence.
- Mixing a base from one family with an SFT/DPO pair from another.
- Treating forced-choice accuracy or reward margin as a free-generation quality score.

## On a real job

Start by getting agreement about the comparison a technician is qualified to make. Keep label histories and
checkpoint IDs, include out-of-distribution cases, and monitor a narrow pilot with the previous checkpoint ready.

→ Back to the [challenges index](README.md)
