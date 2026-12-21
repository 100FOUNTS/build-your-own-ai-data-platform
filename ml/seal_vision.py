"""Private R14 reference implementation."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import perf_counter

import numpy as np
import onnxruntime as ort
import torch
from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static
from torch import nn


class SealNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(1, 12, 5, padding=2),
            nn.BatchNorm2d(12),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(12, 20, 5, padding=2),
            nn.BatchNorm2d(20),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(20, 24, 3, padding=1),
            nn.BatchNorm2d(24),
            nn.ReLU(),
            nn.AdaptiveMaxPool2d(1),
            nn.Flatten(),
            nn.Linear(24, 1),
        )

    def forward(self, images):
        return self.features(images).flatten().sigmoid()


def pixels(images):
    return np.asarray(images[:, None], dtype=np.float32) / np.float32(255)


def session(model):
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return ort.InferenceSession(model, sess_options=options, providers=["CPUExecutionProvider"])


def score(runtime, images):
    return runtime.run(None, {"images": pixels(images)})[0]


def choose_threshold(scores, labels, miss_cost, false_stop_cost):
    scores = np.asarray(scores, dtype=np.float64)
    thresholds = np.unique(np.r_[0.0, scores, np.nextafter(float(np.max(scores)), np.inf)])
    thresholds = thresholds[thresholds <= 1]
    alerts = scores[None] >= thresholds[:, None]
    losses = ((~alerts) & (labels == 1)).sum(axis=1) * miss_cost
    losses += (alerts & (labels == 0)).sum(axis=1) * false_stop_cost
    return float(thresholds[np.flatnonzero(losses == losses.min())[-1]])


def benchmark(run, images, *, warmup, repeats, clock=perf_counter):
    for i in range(warmup):
        run(images[i % len(images)])
    timings = []
    for i in range(repeats):
        frame = images[i % len(images)]
        start = clock()
        run(frame)
        timings.append((clock() - start) * 1000)
    p50, p95 = np.percentile(timings, [50, 95])
    return {"p50_ms": float(p50), "p95_ms": float(p95)}


class Calibration(CalibrationDataReader):
    def __init__(self, images):
        self.batches = iter(np.array_split(pixels(images), 8))

    def get_next(self):
        batch = next(self.batches, None)
        return {"images": batch} if batch is not None else None


def train(data: Path, out: Path, seed: int):
    out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(2)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    with np.load(data, allow_pickle=False) as dataset:
        x = torch.from_numpy(pixels(dataset["train_images"]))
        y = torch.tensor(dataset["train_labels"], dtype=torch.float32)
        val_images, val_labels = dataset["val_images"], dataset["val_labels"]
    model = SealNet()
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.004)
    for epoch in range(16):
        if epoch == 11:
            optimizer.param_groups[0]["lr"] = 0.0015
        order = rng.permutation(len(x))
        for start in range(0, len(order), 64):
            indices = order[start : start + 64]
            loss = nn.functional.binary_cross_entropy(model(x[indices]), y[indices])
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
    model.eval()
    example = x[:3]
    torch.jit.trace(model, example).save(str(out / "trained.pt"))
    torch.onnx.export(
        model,
        (example,),
        str(out / "fp32.onnx"),
        dynamo=False,
        opset_version=17,
        input_names=["images"],
        output_names=["score"],
        dynamic_axes={"images": {0: "batch"}, "score": {0: "batch"}},
    )
    selected = rng.choice(len(x), size=min(160, len(x)), replace=False)
    quantize_static(
        out / "fp32.onnx",
        out / "int8.onnx",
        Calibration(np.round(x[selected, 0].numpy() * 255).astype(np.uint8)),
        quant_format=QuantFormat.QDQ,
        activation_type=QuantType.QUInt8,
        weight_type=QuantType.QInt8,
        per_channel=True,
    )
    report = {}
    for key in ("fp32", "int8"):
        path = out / f"{key}.onnx"
        runtime = session(str(path))
        scores = score(runtime, val_images)
        stats = benchmark(lambda frame: score(runtime, frame[None]), val_images, warmup=20, repeats=120)
        report[key] = {
            **stats,
            "bytes": path.stat().st_size,
            "accuracy": float(np.mean((scores >= 0.5) == val_labels)),
            "warmup": 20,
            "repeats": 120,
        }
    report["threshold"] = choose_threshold(scores, val_labels, 20, 1)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def release(store, version):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", version):
        raise ValueError("Invalid release identifier.")
    return store / version


def install(store, version, model_path, threshold):
    if not 0 <= threshold <= 1:
        raise ValueError("Threshold must be a probability.")
    dest = release(store, version)
    store.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise ValueError("Release identifiers are immutable.")
    with TemporaryDirectory(dir=store, prefix=".stage-") as stage:
        staging = Path(stage) / "release"
        staging.mkdir()
        shutil.copyfile(model_path, staging / "model.onnx")
        (staging / "config.json").write_text(json.dumps({"threshold": threshold}), encoding="utf-8")
        manifest = json.dumps(
            {name: sha((staging / name).read_bytes()) for name in ("config.json", "model.onnx")},
            sort_keys=True,
        ).encode()
        (staging / "manifest.json").write_bytes(manifest)
        staging.rename(dest)
    return sha(manifest)


def verified(store, pointer):
    folder = release(store, pointer["version"])
    try:
        supplied = (folder / "manifest.json").read_bytes()
        if sha(supplied) != pointer["digest"]:
            raise ValueError("Manifest does not match the trusted release digest.")
        manifest = json.loads(supplied)
        blobs = {name: (folder / name).read_bytes() for name in ("config.json", "model.onnx")}
        if any(sha(content) != manifest[name] for name, content in blobs.items()):
            raise ValueError("Package content does not match its manifest.")
        threshold = float(json.loads(blobs["config.json"])["threshold"])
        if not 0 <= threshold <= 1:
            raise ValueError("Invalid package threshold.")
    except (KeyError, OSError, TypeError) as exc:
        raise ValueError("Package cannot be loaded.") from exc
    try:
        runtime = session(blobs["model.onnx"])
    except Exception as exc:
        raise ValueError("Packaged model cannot be loaded on CPU.") from exc
    return runtime, threshold


def pointer_state(store):
    path = store / "active.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def change_pointer(store, active, previous):
    with NamedTemporaryFile(mode="w", dir=store, encoding="utf-8", delete=False) as stream:
        json.dump({"active": active, "previous": previous}, stream)
    Path(stream.name).replace(store / "active.json")


def activate(store, version, manifest_sha256):
    pointer = {"version": version, "digest": manifest_sha256}
    verified(store, pointer)
    state = pointer_state(store)
    if state.get("active") != pointer:
        change_pointer(store, pointer, state.get("active"))


def rollback(store):
    state = pointer_state(store)
    previous = state.get("previous")
    if previous is None:
        raise ValueError("No previous release.")
    verified(store, previous)
    change_pointer(store, previous, state["active"])


dy, dx = np.indices((48, 48)) - 23.5
angles = np.arctan2(dy, dx)
radii = np.hypot(dx, dy)
edges = np.linspace(-np.pi, np.pi, 17)
sectors = [(angles >= lo) & (angles < hi) & (radii > 7) & (radii < 21) for lo, hi in zip(edges, edges[1:])]


def load(store):
    pointer = pointer_state(store).get("active")
    if pointer is None:
        raise ValueError("No active release.")
    runtime, threshold = verified(store, pointer)

    def inspect(image):
        if image.shape != (48, 48) or image.dtype != np.uint8:
            return "review"
        values = image.astype(np.float32)
        contrast = np.percentile(np.abs(np.diff(values, axis=1)), 97)
        background = np.median(values)
        coverage = sum(np.max(values[m]) - background > 54 for m in sectors)
        if contrast < 45 or coverage < 13:
            return "review"
        return "stop" if float(score(runtime, image[None])[0]) >= threshold else "pass"

    return inspect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("train",))
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    train(args.data, args.out, args.seed)


if __name__ == "__main__":
    main()
