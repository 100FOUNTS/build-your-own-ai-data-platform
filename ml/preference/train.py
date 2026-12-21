"""Run a small base/SFT/DPO comparison on the R12 platform fixtures."""

from __future__ import annotations

import argparse
import gc
import json
import time
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, TrainerCallback, set_seed
from trl import DPOConfig, DPOTrainer, SFTConfig, SFTTrainer

from ml.preference.pipeline import build_pairs, evaluate, read_rows

MODELS = {
    "cpu": ("HuggingFaceTB/SmolLM2-135M-Instruct", "12fd25f77366fa6b3b4b768ec3050bf629380bac"),
    "qwen": ("Qwen/Qwen3-0.6B", "c1899de289a04d12100db370d81485cdf75e47ca"),
}
FIXTURES = Path("platform/challenges/r12")
BETA = 0.1


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_rows(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows),
                    encoding="utf-8")


def render(tokenizer, text, task):
    if task == "preference":
        text = f"Write one sentence for the handoff. Record what was observed and mark uncertainty. Note: {text}"
    return tokenizer.apply_chat_template([{"role": "user", "content": text}], tokenize=False,
                                         add_generation_prompt=True, enable_thinking=False)


def score(model, tokenizer, rows, predictions, system, device):
    model.eval()
    with torch.inference_mode():
        for row, prediction in zip(rows, predictions, strict=True):
            prompt = render(tokenizer, row["prompt"], row["task"])
            prefix = tokenizer.encode(prompt, add_special_tokens=False)
            scores = []
            for option in ("a", "b"):
                answer = tokenizer.encode(row[option] + tokenizer.eos_token, add_special_tokens=False)
                ids = torch.tensor([prefix + answer], device=device)
                logits = model(input_ids=ids, use_cache=False).logits[0, len(prefix) - 1:-1].float()
                tokens = ids[0, len(prefix):]
                log_probs = logits.log_softmax(dim=-1)
                scores.append(log_probs.gather(1, tokens[:, None]).sum().item())
            prediction["scores"][system] = scores


class Budget(TrainerCallback):
    def __init__(self, stop_at):
        self.stop_at = stop_at

    def on_step_end(self, args, state, control, **kwargs):
        if time.monotonic() >= self.stop_at:
            control.should_training_stop = True


def common(args, phase, device):
    return dict(output_dir=str(args.out / phase), use_cpu=device.type == "cpu", max_length=160,
                max_steps=args.sft_steps if phase == "sft" else args.dpo_steps, per_device_train_batch_size=1,
                learning_rate=1e-4, seed=12, bf16=False, fp16=False, gradient_checkpointing=False,
                logging_steps=1, optim="adamw_torch", save_strategy="no", report_to=[])


def lora():
    return LoraConfig(r=4, lora_alpha=8, target_modules=["q_proj", "v_proj"], task_type="CAUSAL_LM")


def run(args):
    device = torch.device(args.device)
    torch.set_num_threads(4)
    set_seed(12)
    model_id, revision = MODELS[args.model]
    tokenizer = AutoTokenizer.from_pretrained(model_id, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(model_id, revision=revision, dtype=torch.float32).to(device)
    started = time.monotonic()
    pairs, audit = build_pairs(read_rows(FIXTURES / "technician_votes.jsonl"))
    frozen = read_rows(FIXTURES / "frozen_eval.jsonl")
    normalized = {" ".join(row["prompt"].split()) for row in frozen}
    if any(pair["prompt"] in normalized for pair in pairs):
        raise ValueError("Training data includes a frozen evaluation prompt.")
    write_rows(args.out / "pairs.jsonl", pairs)
    token_lengths = dict(chosen_longer=0, chosen_shorter=0, equal_length=0)
    for pair in pairs:
        chosen, rejected = [len(tokenizer.encode(pair[option], add_special_tokens=False))
                            for option in ("chosen", "rejected")]
        key = "chosen_longer" if chosen > rejected else "chosen_shorter" if chosen < rejected else "equal_length"
        token_lengths[key] += 1
    write_json(args.out / "audit.json", {**audit, "token_lengths": token_lengths})
    pairs = [{**p, "prompt": render(tokenizer, p["prompt"], "preference")} for p in pairs]
    predictions = [dict(id=row["id"], scores={}) for row in frozen]
    score(model, tokenizer, frozen, predictions, "base", device)

    sft_data = Dataset.from_list([dict(prompt=p["prompt"], completion=p["chosen"]) for p in pairs])
    sft = SFTTrainer(model=model, args=SFTConfig(**common(args, "sft", device), completion_only_loss=True),
                     processing_class=tokenizer, train_dataset=sft_data, peft_config=lora(),
                     callbacks=[Budget(started + 12 * 60)])
    sft.train()
    score(sft.model, tokenizer, frozen, predictions, "sft", device)
    sft.model.save_pretrained(args.out / "sft_adapter")
    sft_log = sft.state.log_history
    sft_steps = sft.state.global_step
    model = sft.model.merge_and_unload()
    del sft
    gc.collect()

    # The frozen, merged SFT state is the DPO reference. Cache its train-pair scores once.
    dpo = DPOTrainer(model=model, args=DPOConfig(**common(args, "dpo", device), beta=BETA,
                                                precompute_ref_log_probs=True),
                     processing_class=tokenizer, train_dataset=Dataset.from_list(pairs), peft_config=lora(),
                     callbacks=[Budget(started + 29 * 60)])
    dpo.train()
    score(dpo.model, tokenizer, frozen, predictions, "dpo", device)
    dpo.model.save_pretrained(args.out / "dpo_adapter")
    elapsed = time.monotonic() - started
    write_json(args.out / "run.json", dict(model=model_id, revision=revision, sft=sft_log,
                                          dpo=dpo.state.log_history, seconds=elapsed, beta=BETA,
                                          device=str(device), seed=12, sft_steps=sft_steps,
                                          dpo_steps=dpo.state.global_step))
    write_rows(args.out / "predictions.jsonl", predictions)
    report = evaluate(frozen, read_rows(args.out / "predictions.jsonl"), beta=BETA)
    write_json(args.out / "report.json", report)
    print(json.dumps(report, indent=2))
    print(f"{elapsed:.1f} s after loading model weights")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=("cpu", "mps", "cuda"), default="cpu")
    parser.add_argument("--model", choices=tuple(MODELS))
    parser.add_argument("--sft-steps", type=int, default=4)
    parser.add_argument("--dpo-steps", type=int, default=6)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.model = args.model or ("cpu" if args.device == "cpu" else "qwen")
    args.out.mkdir(parents=True, exist_ok=False)
    run(args)


if __name__ == "__main__":
    main()
