"""Tiny CPU DDP run with epoch-boundary recovery."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from datetime import timedelta
from pathlib import Path

import torch
import torch.distributed as dist
from torch.nn.parallel import DistributedDataParallel
from torch.utils.data import DistributedSampler


def save_checkpoint(state, checkpoint):
    with tempfile.NamedTemporaryFile(dir=checkpoint.parent, delete=False) as output:
        temp = Path(output.name)
        try:
            torch.save(state, output)
            output.flush()
            os.fsync(output.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, checkpoint)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def train(args):
    rank, world = dist.get_rank(), dist.get_world_size()
    rows = json.loads(args.data.read_text(encoding="utf-8"))
    if len(rows) % (2 * world):
        raise ValueError("Dataset size must be divisible by twice the world size.")
    args.out.mkdir(parents=True, exist_ok=True)
    checkpoint = args.out / "checkpoints" / "latest.pt"
    if rank == 0:
        checkpoint.parent.mkdir(exist_ok=True)

    model = torch.nn.Linear(2, 1, dtype=torch.float64)
    with torch.no_grad():
        model.weight.copy_(torch.tensor([[0.25, -0.125]], dtype=torch.float64))
        model.bias.zero_()
    model = DistributedDataParallel(model)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1, momentum=0.7)
    start_epoch = 0
    if args.resume:
        state = torch.load(checkpoint, weights_only=True)
        model.module.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        start_epoch = state["next_epoch"]

    sampler = DistributedSampler(rows, shuffle=True, seed=args.seed)
    for epoch in range(start_epoch, args.epochs):
        sampler.set_epoch(epoch)
        indices = list(sampler)
        batches, losses = [], []
        for offset in range(0, len(indices), 2):
            batch = [rows[i] for i in indices[offset:offset + 2]]
            x = torch.tensor([row["x"] for row in batch], dtype=torch.float64)
            y = torch.tensor([row["y"] for row in batch], dtype=torch.float64)
            optimizer.zero_grad()
            loss = (model(x).flatten() - y).square().mean()
            loss.backward()
            optimizer.step()
            batches.append([row["id"] for row in batch])
            losses.append(loss.item())
        write_json(args.out / f"rank-{rank}-epoch-{epoch}.json", {
            "batches": batches, "loss": sum(losses) / len(losses),
            "weight": model.module.weight.detach().flatten().tolist(), "bias": model.module.bias.item(),
        })
        if rank == 0:
            save_checkpoint(dict(next_epoch=epoch + 1, model=model.module.state_dict(),
                                 optimizer=optimizer.state_dict()), checkpoint)
        dist.barrier()
        if args.pause_after == epoch + 1:
            write_json(args.out / f"ready-rank-{rank}.json", {"pid": os.getpid()})
            while True:
                time.sleep(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--pause-after", type=int)
    args = parser.parse_args()
    torch.set_num_threads(1)
    dist.init_process_group("gloo", timeout=timedelta(seconds=25))
    try:
        train(args)
    finally:
        dist.destroy_process_group()


if __name__ == "__main__":
    main()
