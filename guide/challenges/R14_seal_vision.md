# Challenge R14 — See the defect at the edge

⏱ 5–7 h · Extends **module 17** · Services: none (a one-shot CPU container) · Check: `make challenge-14`
**Tools** — PyTorch, ONNX, ONNX Runtime, NumPy, Docker Compose. **What you practice** — visual inspection, quantization, abstention and offline model releases.
**Mode** — solo, guided or walkthrough. See [modes](../modes.md) and set it with `/mode R14 <mode>`.

## The request

**Inés Morales, the repair bay's quality technician**, brings you a tray of pump seals at the end of a shift. “We miss little breaks in the ring when we're clearing a backlog. Could the box by the camera tell us which ones to hold? The light gets moved when we clean the bench, and the box won't have internet. I need something I can undo before the next shift.”

Ask what “hold” means, what should happen when the camera cannot see a seal, and how much time a wrong decision costs.

<details><summary>What Inés can confirm</summary>

Start on an inspection bench with manual review. A missed crack costs 20 bench units and a false stop on an intact seal costs 1. A missing seal, another part or an out-of-focus image should go to the technician. For this prototype, compare latency on the same CPU. The shift lead has yet to agree a latency target for the actual camera and terminal. The package and its expected digest arrive through the maintenance handoff. Inés wants to keep the prior version locally.

</details>

## What you will build

Train a small CNN on synthetic grayscale crops. Export its probabilities to ONNX, quantize the model to INT8 and compare both artifacts on the same CPU. Choose a policy using the validation set, send unreliable frames to review, and rehearse installing, activating and rolling back a version with the network disconnected.

## Why this challenge exists

A faster model can still slow the bay down if it stops too many intact seals. A good accuracy number can hide a model that fails after the camera is moved. Inés needs to see those separately, and needs a way to get back to a working version if a package fails after the handoff.

## Concepts

- **CNN (convolutional neural network)** — a shared filter can learn the same break at different places on a ring. Keep the network and its training set small enough for CPU iteration.
- **FP32 export and INT8 quantization** — ONNX stores a graph portable to a compatible runtime. Quantized weights and, depending on the method, activations use fewer bits. Calibration for static quantization needs representative training frames.
- **Decision threshold and abstention** — a defect probability becomes a stop or pass only on a usable frame. Report the share sent to review alongside the error rates. A confident score can still come from the wrong part.
- **Tail latency** — p50 is a typical single-frame inference and p95 shows the slower end. Session creation and camera acquisition have their own costs.
- **Release manifest** — a trusted digest refers to one set of bytes. The model and its threshold must travel together because both affect what the technician sees.

## The contract

Write `ml/seal_vision.py`. The platform generator `platform/vision/seals.py` provides 48 × 48 grayscale crops. The nominal, lighting and camera conditions have labels `0` (sound) and `1` (cracked). Blurred and unknown frames have label `-1` (review). A changed light shifts brightness and contrast. The camera condition shifts position, scale and noise.

### Train and export

Run `python -m ml.seal_vision train --data <npz> --out <dir> --seed <int>`. The input archive has `train_images`, `val_images` (uint8 arrays of shape `[N,48,48]`), and matching int64 vectors `train_labels`, `val_labels` with values 0 or 1. Fit with the provided training set on CPU. Use validation to choose the threshold. The check gives you another archive in the same format. The expected runtime is a few minutes.

In the output directory write:

- `trained.pt`, your trained CNN as a CPU-loadable TorchScript model, and standalone `fp32.onnx` and `int8.onnx` files. Each accepts float32 tensors shaped `[N,1,48,48]`, with pixels divided by 255, and returns one float probability per image as a vector of shape `[N]`. Both ONNX graphs have one input named `images`, a variable batch size and one output. The INT8 graph must use quantized weights in a computation path. Run both using ONNX Runtime's CPU provider.
- `report.json` with `threshold` and objects `fp32` and `int8`. Each object has `accuracy` at a cutoff of 0.5 on the supplied validation set (fraction 0–1), `bytes` (file length), `warmup`, `repeats`, `p50_ms` and `p95_ms`. Use at least 20 warm-up calls and 100 measured calls per model, batch size one, on the same host. Time inference with a loaded session and report the measured values.
- `choose_threshold(scores, labels, miss_cost, false_stop_cost) -> float`. Accept one-dimensional probability and binary label arrays with the same nonzero length and nonnegative costs. Return a threshold in [0,1] that minimizes `miss_cost × misses + false_stop_cost × false stops` when `score >= threshold` fires. Any minimizer is valid. For the report use **INT8 validation probabilities** and costs 20 and 1.
- `benchmark(run, images, *, warmup, repeats, clock=...)` returns a dict with `p50_ms` and `p95_ms`. Here `run(frame)` processes one raw uint8 frame. Call it `warmup` times before reading the clock, cycling through images in order from the first. Start again at the first frame for the measured calls and take a clock reading immediately before and after each call. The clock gives seconds (use a monotonic performance clock by default). Report the linear 50th and 95th percentiles in milliseconds.

On each of the three unseen labeled conditions the exported FP32 scores must match the trained model (absolute and relative tolerances both `1e-4`). At cutoff 0.5, INT8 may lose at most **4 percentage points** of accuracy from FP32 on each condition. INT8 needs **90%** accuracy nominally, and **80%** or more on each shift with a drop of at most **12 percentage points** from nominal. These are bench gates. The check has no machine-specific speed gate.

### Package and inspect

Expose these Python functions, using `pathlib.Path` for `store` and `model_path`:

- `install(store, version, model_path, threshold) -> str` stages an immutable version in `store/<version>/`. A version is 1–64 ASCII letters, numbers, hyphens or underscores, starting with a letter or number. Store `model.onnx`, `config.json` (with numeric `threshold`), and `manifest.json` (mapping those two filenames to the lowercase SHA-256 digest of each file). Return the lowercase SHA-256 digest of the exact manifest bytes. An existing version or invalid threshold raises `ValueError`.
- `activate(store, version, manifest_sha256)` takes the expected manifest digest from the handoff. Verify the manifest and both files before switching the persistent pointer atomically. Keep the prior version and its trusted digest. A failed verification raises `ValueError` and leaves the active version usable.
- `load(store) -> inspect` loads the active verified model and threshold. `inspect(frame)` returns `"pass"`, `"stop"` or `"review"`. An unusable frame goes to review, including a NumPy array with the wrong shape or dtype. Otherwise use the active INT8 score and its threshold. At least **90%** of unseen nominal frames must get pass or stop (with both actions represented). At least **95%** of each unseen unknown and blurred set must go to review. Loading a missing or damaged active version raises `ValueError`.
- `rollback(store)` verifies and reactivates the previous version and its threshold. A missing or corrupt fallback raises `ValueError` and leaves the current version usable. All release and inspection operations work offline.

## Your task

1. Generate crops and look at several examples from each condition. Pick a seed for training, a separate one for preview evaluation and keep them both in your notes.
2. Train on CPU. Start with a small CNN, then export and check a few probabilities before quantizing anything. If you calibrate INT8, keep calibration inside training. Compare FP32 and INT8 accuracy, model bytes and p50/p95 on the same CPU. Look at each shift separately.
3. Compare the validation policy at costs 20 and 1 with the 0.5 cutoff. Keep both error counts and say where a technician reviews a frame. Report abstention by condition on a fresh generator seed.
4. Install two versions with different thresholds. Load the second offline, try a tampered bundle and roll back. Record which version made each decision.

The one-shot container gives you a CPU environment on macOS (Apple Silicon or Intel), Linux and WSL2. It needs downloads on the first build. Run from the repo root. Put the working files in a temporary directory:

```sh
work=$(mktemp -d)
docker compose --profile vision run --rm --build -T --user "$(id -u):$(id -g)" -v "$work:/work" seal-vision \
  python platform/vision/seals.py --training --seed 42 --out /work/train.npz
docker compose --profile vision run --rm -T --user "$(id -u):$(id -g)" -v "$work:/work" seal-vision \
  python -m ml.seal_vision train --data /work/train.npz --out /work/out --seed 7
```

For a preview capture, use the generator without `--training` and pass `--seed`, `--condition`, `--count` and `--out`. It writes `images` and `labels`. If your host has Python 3.12 wheels for the pinned PyTorch and ONNX Runtime, you can use `uv run --group vision` before the Python commands and `make challenge-14-native` for the check.

## How you will know you are done

`make challenge-14` trains, exports and measures with fresh synthetic captures, recomputes accuracy and calibration, checks the timed calls with a scripted clock and exercises installs, a failed update and rollback in a temporary store. It uses no camera, GPU or network at runtime.

## Deliver it

Open a short PR with install, verify and rollback commands, the CPU and thread count you measured with, the accuracy/size/latency table, the threshold and per-condition review rates. Put your trade-off in `notes/R14_edge_vision.md`. The reviewer asks, “Which result would make you keep FP32 or pause the rollout, and who then handles the tray?”

## Local versus real

| Here | On a real line | What changes |
|---|---|---|
| Generated crops with cracks, blur and two shifts | A labeled capture campaign | Real defects vary by material, wear, contamination and supplier. Synthetic scores do not establish field recall or safety. |
| CPU-only ONNX Runtime | A measured line PC or an accelerator | Try OpenVINO on appropriate Intel hardware or TensorRT on NVIDIA hardware if justified. Recheck operators, precision, latency and gate results on the target device. |
| Trusted digest and two local versions | Signed release handoff, tested recovery and shift ownership | A hash checks bytes against a separately trusted digest. The team also authenticates the publisher, rehearses recovery and tracks which build is running. |

## Your turn (walkthrough mode)

On your own (about 25 minutes), compare nominal coverage and missed cracks after shortening the crop on one side by a few pixels and padding it back to size. Write the failure you expected first, then run the test with any fixed preview seed. Report when the decision should go to Inés. Your mentor reviews your evidence.

## Comprehension questions

1. Which images can go into INT8 calibration, and which images must stay out? Why?
2. If the recall improves and the bench now stops more intact seals, what numbers does Inés need to choose a threshold?
3. How can a small INT8 file still have a worse p95? How would you test that on the actual box?
4. What happens if the last good model is intact but its threshold file was edited?

## Hints

<details><summary>Start with one small spatial problem</summary>

Look for filters that detect a local break in the ring. Check whether your model still sees that feature after downsampling.

</details>

<details><summary>Compare before you optimize</summary>

Keep the same frame order, input scale, batch size and thread count when you compare artifacts. Inspect mismatched probabilities before looking at aggregate accuracy.

</details>

<details><summary>What the camera can tell you</summary>

Look at how much high-frequency detail survives in a blurred crop and how much of the expected object is visible in an unknown crop. Check that your review rule still accepts ordinary lighting variation.

</details>

## Common traps

- Choosing a cutoff from the check captures or letting INT8 calibrate on them.
- Counting review as a correct pass or a correct stop.
- Including the first cold inference in steady-state measurements or dividing a timed batch by its size.
- Copying a model over the active file and leaving its previous threshold behind.
- Promoting a faster model before checking shifts and inspecting its missed defects.

## On a real job

Pair the camera trial with a technician's inspection and hold-out lots from different suppliers. Track lighting, alignment and reject capacity by shift. Test the old package under the same conditions and rehearse the switch back. Start with advice at the bench and agree safety and acceptance gates before connecting anything to the line.

→ Back to the [challenges index](README.md)
