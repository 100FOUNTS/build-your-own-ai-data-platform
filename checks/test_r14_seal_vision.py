"""R14 acceptance checks. All captures and release stores are disposable."""

import hashlib
import importlib
import importlib.util
import json

import numpy as np
import pytest
from conftest import ROOT, ok, py, tail, unique

pytestmark = pytest.mark.challenge


@pytest.fixture(scope="module")
def vision():
    ok(
        (ROOT / "ml/seal_vision.py").is_file(),
        "Create ml/seal_vision.py with the R14 training and edge interfaces.",
    )
    for package in ("onnx", "onnxruntime", "torch"):
        ok(importlib.util.find_spec(package), "Install the vision group or use make challenge-14.")
    module = importlib.import_module("ml.seal_vision")
    for name in ("choose_threshold", "benchmark", "install", "activate", "load", "rollback"):
        ok(
            callable(getattr(module, name, None)),
            f"Expose {name}() so the bench can exercise the R14 workflow.",
        )
    return module


@pytest.fixture(scope="module")
def simulator():
    # The repo's platform/ directory shares a name with a Python standard library module.
    spec = importlib.util.spec_from_file_location("r14_seals", ROOT / "platform/vision/seals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def samples(simulator):
    return simulator.sample


@pytest.fixture(scope="module")
def capture(vision, simulator, tmp_path_factory):
    folder = tmp_path_factory.mktemp("seal-training")
    data = folder / "input.npz"
    captures = simulator.training_data(480291)
    np.savez_compressed(data, **captures)
    out = folder / "out"
    r = py(
        ["-m", "ml.seal_vision", "train", "--data", str(data), "--out", str(out), "--seed", "906"],
        timeout=300,
    )
    ok(
        r.returncode == 0,
        "The CPU training/export command could not build a release from the supplied captures.\n" + tail(r),
    )
    for name in ("trained.pt", "fp32.onnx", "int8.onnx", "report.json"):
        ok((out / name).is_file(), f"Training must leave {name} so the export and release can be audited.")
    return out, (captures["val_images"], captures["val_labels"])


def tensor(images):
    return images[:, None].astype(np.float32) / np.float32(255)


def session(path):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    try:
        return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    except Exception as exc:
        ok(
            False,
            f"{path.name} did not load in ONNX Runtime's CPU provider. The edge needs a usable model.\n{exc}",
        )


def score(run, images):
    try:
        result = run.run(None, {"images": tensor(images)})
    except Exception as exc:
        ok(False, f"The ONNX model could not score a normalized batch using the images input.\n{exc}")
    ok(
        len(result) == 1 and result[0].shape == (len(images),),
        "Export one defect probability per input image, including for a batch.",
    )
    scores = result[0]
    ok(np.all((scores >= 0) & (scores <= 1)), "Defect probabilities must be finite and between zero and one.")
    return scores


def loss(scores, labels, threshold, miss, stop):
    alert = scores >= threshold
    return miss * np.count_nonzero(~alert & (labels == 1)) + stop * np.count_nonzero(alert & (labels == 0))


def check_threshold(scores, labels, threshold, miss, stop):
    scores = scores.astype(np.float64)
    candidates = [*scores, 0, 1]
    want = min(loss(scores, labels, t, miss, stop) for t in candidates)
    ok(
        0 <= threshold <= 1 and loss(scores, labels, threshold, miss, stop) == want,
        "The chosen threshold does not minimize validation cost at the supplied costs. Its errors have different consequences for the line.",
    )


def test_r14_threshold_responds_to_costs(vision):
    scores = np.array([0.58, 0.81, 0.31, 0.6, 0.56])
    labels = np.array([0, 0, 1, 1, 0])
    for miss, stop in [(20, 1), (1, 20)]:
        check_threshold(scores, labels, vision.choose_threshold(scores, labels, miss, stop), miss, stop)
    tied = np.array([0.75, 0.75, 0.75, 1.0], dtype=np.float32)
    labels = np.array([0, 0, 0, 1])
    check_threshold(tied, labels, vision.choose_threshold(tied, labels, 2, 3), 2, 3)


def test_r14_export_and_shift(capture, samples):
    import onnx
    import torch
    from onnx import TensorProto

    out, _ = capture
    fp = session(out / "fp32.onnx")
    quant = session(out / "int8.onnx")
    model = torch.jit.load(str(out / "trained.pt"), map_location="cpu").eval()
    torch.set_num_threads(1)
    graph = onnx.load(out / "fp32.onnx", load_external_data=False).graph
    q_graph = onnx.load(out / "int8.onnx", load_external_data=False).graph
    ok(
        not any(w.external_data for g in (graph, q_graph) for w in g.initializer),
        "Export standalone ONNX files. A separate weights file would be missing from the release.",
    )
    ok(
        any(node.op_type == "Conv" for node in graph.node),
        "The FP32 export must contain a trained convolution for spatial defects.",
    )
    ok(
        any(
            weight.data_type in (TensorProto.INT8, TensorProto.UINT8) and len(weight.dims) >= 2
            for weight in q_graph.initializer
        )
        and any(
            n.op_type
            in {
                "DequantizeLinear",
                "DynamicQuantizeLinear",
                "MatMulInteger",
                "ConvInteger",
                "QLinearConv",
                "QLinearMatMul",
                "QGemm",
            }
            for n in q_graph.node
        ),
        "The INT8 graph has no quantized weight path. Renaming an FP32 export gives no quantization evidence.",
    )

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    ok(
        isinstance(report, dict) and {"threshold", "int8", "fp32"} <= report.keys(),
        "report.json needs a validation threshold and a measurement entry for each artifact.",
    )
    threshold = report["threshold"]
    _, (v, y) = capture
    val_fp, val_quant = score(fp, v), score(quant, v)
    check_threshold(val_quant, y, threshold, 20, 1)
    accuracy = {}
    for condition, seed in (("nominal", 71123), ("lighting", 9917), ("camera", 7712)):
        images, labels = samples(seed, 240, condition)
        with torch.inference_mode():
            trained = model(torch.from_numpy(tensor(images))).numpy()
        floats, ints = score(fp, images), score(quant, images)
        ok(
            trained.shape == floats.shape and np.allclose(trained, floats, atol=1e-4, rtol=1e-4),
            f"FP32 ONNX disagrees with the trained CPU model on {condition} captures. The edge must classify the model you evaluated.",
        )
        fa, qa = (np.mean((s >= 0.5) == labels) for s in (floats, ints))
        ok(
            fa - qa <= 0.04 + 1e-9,
            f"INT8 loses {fa - qa:.1%} accuracy on {condition}; the allowed loss is 4 points.",
        )
        accuracy[condition] = qa
    ok(
        accuracy["nominal"] >= 0.90,
        "INT8 nominal accuracy is below 90%; bench captures should establish a useful baseline.",
    )
    for condition in ("lighting", "camera"):
        ok(
            accuracy[condition] >= 0.80 and accuracy["nominal"] - accuracy[condition] <= 0.12 + 1e-9,
            f"INT8 {condition} accuracy is {accuracy[condition]:.1%}; need at least 80% and at most 12 points below nominal.",
        )

    for key, scores in (("fp32", val_fp), ("int8", val_quant)):
        entry = report[key]
        ok(
            isinstance(entry, dict)
            and {"bytes", "accuracy", "warmup", "repeats", "p50_ms", "p95_ms"} <= entry.keys(),
            f"The {key} entry must report accuracy, size and measured latency so the two exports can be compared.",
        )
        ok(
            entry["bytes"] == (out / f"{key}.onnx").stat().st_size
            and entry["accuracy"] == pytest.approx(np.mean((scores >= 0.5) == y)),
            f"The {key} size and validation accuracy must match the exported artifact.",
        )
        ok(
            20 <= entry["warmup"] and 100 <= entry["repeats"] and 0 < entry["p50_ms"] <= entry["p95_ms"],
            f"The {key} report needs positive p50/p95 single-frame timings after warm-up.",
        )
        print(
            f"\n  {key}: validation accuracy {entry['accuracy']:.1%}, {entry['bytes']} bytes, "
            f"p50/p95 {entry['p50_ms']:.3f}/{entry['p95_ms']:.3f} ms"
        )
    print(
        "  Unseen INT8 accuracy at 0.5: "
        + ", ".join(f"{name} {value:.1%}" for name, value in accuracy.items())
    )


def test_r14_benchmark_times_single_frames_after_warmup(vision, samples):
    images, _ = samples(142, 4)
    calls, ticks = [], []

    def run(image):
        ok(
            image.shape == (48, 48),
            "A measurement must be a single camera frame, with no batch amortization.",
        )
        calls.append(image.copy())

    def clock():
        ticks.append(len(calls))
        return sum(range(len(calls) + 1)) / 1000

    result = vision.benchmark(run, images, warmup=3, repeats=9, clock=clock)
    ok(
        ticks == [n for i in range(3, 12) for n in (i, i + 1)] and len(calls) == 12,
        "Warm up before timing, then time each inference individually. Cold starts and batched throughput answer different questions.",
    )
    timed = calls[3:]
    ok(
        all(np.array_equal(frame, images[i % len(images)]) for i, frame in enumerate(timed)),
        "Cycle through the supplied images during measurements, as the line sees more than one seal.",
    )
    ok(
        result["p50_ms"] == pytest.approx(8) and result["p95_ms"] == pytest.approx(11.6),
        "Report p50/p95 of the timed samples in milliseconds, using linear percentiles.",
    )


def test_r14_abstention_and_offline_release(vision, capture, samples, tmp_path, monkeypatch):
    import socket

    def offline(*args, **kwargs):
        pytest.fail("An offline release cannot open a network connection.", pytrace=False)

    monkeypatch.setattr(socket, "socket", offline)
    monkeypatch.setattr(socket, "create_connection", offline)
    out, _ = capture
    store = tmp_path / "releases"
    model = out / "int8.onnx"
    known, _ = samples(25017, 160)
    calibration = json.loads((out / "report.json").read_text())["threshold"]
    first = vision.install(store, "shift-a", model, calibration)
    ok(
        first == hashlib.sha256((store / "shift-a/manifest.json").read_bytes()).hexdigest(),
        "Install must return the SHA-256 digest of the exact manifest bytes so the release can be verified.",
    )
    with pytest.raises(ValueError):
        vision.install(store, "shift-a", model, 0)
    with pytest.raises(ValueError):
        vision.rollback(store)
    vision.activate(store, "shift-a", first)
    inspect = vision.load(store)
    nominal_decisions = [inspect(frame) for frame in known]
    ok(
        sum(d != "review" for d in nominal_decisions) >= 0.90 * len(known),
        "At least 90% of normal frames must receive a decision. Reviewing everything gives the operator no relief.",
    )
    direct = score(session(model), known).astype(np.float64)
    ok(
        set(nominal_decisions) >= {"stop", "pass"},
        "Normal captures must exercise both pass and stop. A fixed action cannot separate the two classes.",
    )
    ok(
        all(
            d == ("stop" if p >= calibration else "pass")
            for d, p in zip(nominal_decisions, direct)
            if d != "review"
        ),
        "The active package must apply its own calibrated threshold to the INT8 scores.",
    )
    for condition in ("unknown", "blurred"):
        images, _ = samples(551, 80, condition)
        ok(
            sum(inspect(frame) == "review" for frame in images) >= 0.95 * len(images),
            f"At least 95% of {condition} frames must go to review. The line needs an explicit abstention.",
        )
    ok(inspect(np.zeros((32, 32), dtype=np.uint8)) == "review", "An invalid camera crop must go to review.")
    ok(
        inspect(known[0].astype(np.float32)) == "review",
        "A frame with the wrong pixel type must go to review.",
    )

    second = vision.install(store, "shift-b", model, 0)
    with pytest.raises(ValueError):
        vision.activate(store, "shift-b", first)
    ok(
        vision.load(store)(known[0]) == nominal_decisions[0],
        "An untrusted manifest must leave the active release intact.",
    )
    config = store / "shift-b/config.json"
    saved = config.read_bytes()
    config.write_bytes(saved + b" ")
    with pytest.raises(ValueError):
        vision.activate(store, "shift-b", second)
    config.write_bytes(saved)
    vision.activate(store, "shift-b", second)
    decisions = [vision.load(store)(known[i]) for i in range(2)]
    ok(
        all(d in {"stop", "review"} for d in decisions),
        "Activating a package must load that version's threshold.",
    )

    previous = store / "shift-a/model.onnx"
    saved = previous.read_bytes()
    previous.write_bytes(saved[:-7])
    with pytest.raises(ValueError):
        vision.rollback(store)
    ok(
        vision.load(store)(known[0]) == decisions[0],
        "A corrupt fallback must leave the active release intact.",
    )
    previous.write_bytes(saved)
    vision.rollback(store)
    recovered = vision.load(store)
    ok(
        [recovered(frame) for frame in known] == nominal_decisions,
        "Offline rollback must restore the previous model and threshold.",
    )

    # Exercise a model change independently of the threshold-only update.
    other_model = tmp_path / "opposite-scores.onnx"
    write_opposite_model(model, other_model)
    third = vision.install(store, "shift-c", other_model, 0.5)
    vision.activate(store, "shift-c", third)
    inspect_other = vision.load(store)
    other_scores = score(session(other_model), known)
    other_decisions = [inspect_other(frame) for frame in known]
    ok(
        sum(d != "review" for d in other_decisions) >= 0.90 * len(known)
        and all(
            d == ("stop" if p >= 0.5 else "pass")
            for d, p in zip(other_decisions, other_scores)
            if d != "review"
        ),
        "A newly loaded version must use its own model bytes. Updating only the policy leaves old predictions at the edge.",
    )
    vision.rollback(store)
    recovered = vision.load(store)
    ok(
        [recovered(frame) for frame in known] == nominal_decisions,
        "Rollback must recover the prior model behavior.",
    )
    previous.write_bytes(saved[:-7])
    with pytest.raises(ValueError):
        vision.load(store)


def write_opposite_model(source, destination):
    import onnx
    from onnx import helper

    artifact = onnx.load(source)
    graph = artifact.graph
    output = graph.output[0]
    probability = output.name
    one = unique("one")
    output.name = unique("opposite_score")
    graph.initializer.append(helper.make_tensor(one, output.type.tensor_type.elem_type, [], [1.0]))
    graph.node.append(helper.make_node("Sub", [one, probability], [output.name]))
    onnx.save(artifact, destination)
