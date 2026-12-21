"""Synthetic grayscale seal crops. No photos, downloads or plant records."""

import argparse
from pathlib import Path

import numpy as np

SIDE = 48
CONDITIONS = ("nominal", "lighting", "camera", "blurred", "unknown")
_GRID = np.indices((SIDE, SIDE), dtype=np.float32)


def sample(seed: int, count: int, condition: str = "nominal") -> tuple[np.ndarray, np.ndarray]:
    """Return uint8 images [N,48,48] and int64 labels (0 sound, 1 cracked, -1 review)."""
    if condition not in CONDITIONS or count < 1:
        raise ValueError("Choose a known condition and a positive image count.")
    rng = np.random.default_rng(seed)
    labels = np.arange(count, dtype=np.int64) % 2
    rng.shuffle(labels)
    images = np.empty((count, SIDE, SIDE), dtype=np.uint8)
    for index, label in enumerate(labels):
        images[index] = _frame(rng, bool(label), condition)
    if condition in ("blurred", "unknown"):
        labels.fill(-1)
    return images, labels


def _frame(rng: np.random.Generator, cracked: bool, condition: str) -> np.ndarray:
    dy, dx = _GRID - (SIDE - 1) / 2
    jitter = 4.0 if condition == "camera" else 1.6
    dx = dx + rng.uniform(-jitter, jitter)
    dy = dy + rng.uniform(-jitter, jitter)
    if condition == "camera":
        dx, dy = dx * rng.uniform(0.86, 1.14), dy * rng.uniform(0.86, 1.14)
    radius = np.hypot(dx, dy)
    angle = np.arctan2(dy, dx)
    ring = np.abs(radius - rng.uniform(12.4, 14.2)) <= rng.uniform(2.5, 3.5)
    if condition == "unknown":
        # Empty tray or a straight slotted part under the same light.
        ring = (np.abs(dx + 0.3 * dy) < rng.uniform(1, 6)) if rng.random() < 0.6 else np.zeros_like(ring)
    direction = rng.uniform(-np.pi, np.pi)
    arc = np.abs(np.angle(np.exp(1j * (angle - direction))))
    if cracked and condition != "unknown":
        ring &= arc > rng.uniform(0.12, 0.29)
    gain = rng.uniform(0.68, 0.86) if condition == "lighting" else rng.uniform(0.86, 1.14)
    light = rng.uniform(0.5, 1.15) if condition == "lighting" else rng.uniform(-0.42, 0.42)
    frame = 49 + rng.uniform(-12, 12) + light * dx + gain * ring * (133 + 17 * np.cos(2 * angle))
    if condition == "blurred":
        # Strong defocus, with sensor noise added after the blur.
        padded = np.pad(frame, 5, mode="edge")
        frame = np.lib.stride_tricks.sliding_window_view(padded, (11, 11)).mean(axis=(-2, -1))
    frame += rng.normal(0, 4 + (condition == "camera") * 2, radius.shape)
    return frame.clip(0, 255).round().astype(np.uint8)


def training_data(seed: int) -> dict[str, np.ndarray]:
    """Make a small CPU training set and a separately generated nominal validation set."""
    train = [
        sample(seed + offset, count, condition)
        for offset, (condition, count) in enumerate((("nominal", 1200), ("camera", 400), ("lighting", 400)))
    ]
    val_images, val_labels = sample(seed + len(train), 160)
    return {
        "train_images": np.concatenate([images for images, _ in train]),
        "train_labels": np.concatenate([labels for _, labels in train]),
        "val_images": val_images,
        "val_labels": val_labels,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, default=160)
    parser.add_argument("--condition", choices=CONDITIONS, default="nominal")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--training", action="store_true", help="Write train and validation arrays.")
    args = parser.parse_args()
    if args.training:
        arrays = training_data(args.seed)
    else:
        images, labels = sample(args.seed, args.count, args.condition)
        arrays = {"images": images, "labels": labels}
    np.savez_compressed(args.out, **arrays)


if __name__ == "__main__":
    main()
