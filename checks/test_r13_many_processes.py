"""R13 measures a scripted endpoint and kills a real CPU training worker."""

from __future__ import annotations

import importlib
import json
import math
import os
import random
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import torch
import torch.distributed as dist
from conftest import ROOT, ok, py, read_json, tail, unique, wait_until

pytestmark = pytest.mark.challenge


@pytest.fixture(scope="module")
def capacity():
    ok((ROOT / "services/edge/capacity.py").is_file(),
       "Missing services/edge/capacity.py. The serving check needs both raw measurements and a capacity plan.")
    return importlib.import_module("services.edge.capacity")


@contextmanager
def scripted_server(script, overlap):
    entered = []
    condition = threading.Condition()
    active, peak = 0, 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            nonlocal active, peak
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            prompt = body.get("prompt")
            with condition:
                active += 1
                peak = max(peak, active)
                entered.append((self.path, body))
                condition.notify_all()
                # Hold the first batch until it overlaps. A serial client can still finish and report failure.
                condition.wait_for(lambda: peak >= overlap, timeout=1.0)
            try:
                status, timings, latency = script.get(prompt, (400, None, 0))
                time.sleep(latency)
                content = json.dumps({"timings": timings, "content": "scripted"}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                with condition:
                    active -= 1

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", entered, lambda: peak
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("cache", [False, True])
def test_load_generator_records_actual_responses(capacity, cache):
    prompts = [f"Desk notes, shared prefix, request {i}" for i in range(7)]
    script = {p: (200, dict(predicted_n=i + 1, prompt_n=17 - i, cache_n=i if cache else 0), 0.01)
              for i, p in enumerate(prompts)}
    script[prompts[-3]] = (503, None, 0)
    script[prompts[-2]] = (200, None, 0)
    script[prompts[-1]] = (200, script[prompts[-1]][1], 1.5)
    with scripted_server(script, overlap=3) as (url, entered, peak):
        run = capacity.measure(url, prompts, concurrency=3, cache_prompt=cache, n_predict=9, timeout_s=0.6)

    ok(peak() == 3, "The load generator must overlap requests and respect the concurrency limit.")
    ok(Counter(b.get("prompt") for _, b in entered) == Counter(prompts),
       "Send each prompt exactly once, including when the server returns an error.")
    for path, body in entered:
        ok(path == "/completion" and body.get("cache_prompt") is cache and body.get("stream") is False
           and body.get("n_predict") == 9 and body.get("temperature") == 0,
           "Use the native non-streaming completion endpoint, with the requested cache and generation limits.")
    ok(run["concurrency"] == 3, "Save the concurrency with each run so the curve can be reconstructed.")
    rows = run["requests"]
    ok(sorted(row["index"] for row in rows) == list(range(len(prompts))),
       "Raw measurements must contain one row per input, including failures.")
    for row in rows:
        i = row["index"]
        status, counts, _ = script[prompts[i]]
        if i >= len(prompts) - 2:
            status = 0
        ok(row["start_s"] >= 0 and math.isfinite(row["end_s"]) and row["end_s"] > row["start_s"],
           "Save finite monotonic timestamps so p95 includes the actual request wait.")
        elapsed = row["end_s"] - row["start_s"]
        if status == 200:
            ok(elapsed >= 0.005, "Successful timings must include the server's processing delay.")
        if i == len(prompts) - 1:
            ok(elapsed >= 0.5, "The timed-out request must still include the time spent waiting.")
        expected = [counts[field] if status == 200 else 0 for field in ("predicted_n", "prompt_n", "cache_n")]
        ok(row["status"] == status
           and [row[f"{name}_tokens"] for name in ("generated", "prompt", "cached")] == expected,
           "Record measured server counts on success and keep HTTP failures, malformed replies and timeouts visible.")


def raw_run(level, duration, latencies, *, errors=0):
    rows = []
    for index, latency in enumerate(latencies):
        end = latency if index == 0 else duration * (index + 1) / len(latencies)
        # At least one request anchors the start at zero. The last request anchors the end.
        start = 0 if index == 0 else max(0.0, end - latency)
        rows.append(dict(index=index, start_s=start, end_s=end, status=503 if index < errors else 200,
                         generated_tokens=0 if index < errors else 2 + index % 7,
                         prompt_tokens=11, cached_tokens=0))
    return dict(concurrency=level, requests=rows[::-1])


@pytest.mark.parametrize("slo,peak,selected,saturation,replicas", [
    (250, 23, 4, 4, 4), (100, 23, 2, 4, 4), (20, 23, None, 1, None),
    (250, 6, 4, 4, 1), (300, 0, 4, 4, 0),
])
def test_plan_is_recomputed_from_raw_measurements(capacity, slo, peak, selected, saturation, replicas):
    runs = [
        raw_run(1, 4.0, [0.045] * 22),
        raw_run(2, 2.3, [0.070] * 21 + [0.240]),
        raw_run(4, 2.2, [0.145] * 20 + [0.225, 0.320]),
        raw_run(8, 1.5, [0.24] * 22, errors=1),
        raw_run(12, 1.0, [0.04] * 22, errors=22),
    ]
    plan = capacity.capacity_plan(runs[::-1], slo_ms=slo, peak_rps=peak)
    ok(plan["recommended_concurrency"] == selected and plan["replicas"] == replicas,
       "Size replicas from the highest measured SLO-passing request rate, with headroom and no failed requests.")
    ok(plan["saturation_concurrency"] == saturation,
       "Report the first measured saturation or SLO failure, including a failure at the first level.")
    expected_rate = {1: 5.5, 2: 22 / 2.3, 4: 10}
    ok(plan["safe_rps_per_replica"] == pytest.approx(0.7 * expected_rate.get(selected, 0)),
       "Headroom applies to successful request throughput per replica.")
    ok([row["concurrency"] for row in plan["curve"]] == [1, 2, 4, 8, 12],
       "Show each concurrency in order so a reviewer can see the knee and failures.")
    for index, (run, measured) in enumerate(zip(runs, plan["curve"], strict=True)):
        good = [r for r in run["requests"] if r["status"] == 200]
        duration = (4.0, 2.3, 2.2, 1.5, 1.0)[index]
        p95 = (45, 70, 225, 240, None)[index]
        if p95 is None:
            ok(measured["p95_ms"] is None, "An all-error run has no success latency percentile.")
        else:
            ok(measured["p95_ms"] == pytest.approx(p95), "Use nearest-rank p95 on completed successful requests.")
        ok(measured["generated_tokens_per_s"] == pytest.approx(sum(r["generated_tokens"] for r in good) / duration)
           and measured["requests_per_s"] == pytest.approx(len(good) / duration),
           "Divide successful work by elapsed wall time, including the time spent on failed requests.")
        ok(measured["error_rate"] == pytest.approx(1 - len(good) / 22)
           and measured["passes"] is (len(good) == 22 and p95 <= slo),
           "A fast error is still an SLO failure.")


def test_plan_can_report_no_observed_saturation(capacity):
    runs = [raw_run(1, 2.0, [0.03] * 6), raw_run(2, 1.0, [0.04] * 6)]
    plan = capacity.capacity_plan(runs, slo_ms=500, peak_rps=9)
    ok(plan["saturation_concurrency"] is None and plan["recommended_concurrency"] == 2,
       "An increasing SLO-passing curve can end before saturation. Do not invent a knee.")


def test_curve_cli_saves_observations(capacity, tmp_path):
    prompts = ["Dock pass", "Count check", "Dock pass", "Bad scan"]
    source = tmp_path / "prompts.json"
    source.write_text(json.dumps(prompts), encoding="utf-8")
    evidence = tmp_path / "curve.json"
    timings = dict(predicted_n=6, prompt_n=7, cache_n=2)
    script = {"Dock pass": (200, timings, 0.005), "Count check": (200, timings, 0.005),
              "Bad scan": (503, None, 0)}
    with scripted_server(script, overlap=1) as (url, entered, _):
        result = py(["-m", "services.edge.capacity", "--url", url, "--prompts", str(source),
                     "--levels", "1", "2", "--n-predict", "11", "--timeout", "2", "--cache",
                     "--slo-ms", "700", "--peak-rps", "4", "--out", str(evidence)], timeout=20)
    ok(result.returncode == 0 and evidence.is_file(),
       "Save both the raw sweep and the capacity plan so someone can review them after the run.\n" + tail(result))
    saved = read_json(evidence)
    settings = dict(url=url, cache_prompt=True, n_predict=11, timeout_s=2, slo_ms=700, peak_rps=4)
    ok(all(saved.get(key) == val for key, val in settings.items()),
       "Save the workload and SLO settings used to produce the curve.")
    runs = sorted(saved["runs"], key=lambda run: run["concurrency"])
    ok([run["concurrency"] for run in runs] == [1, 2] and all(len(run["requests"]) == 4 for run in runs),
       "Report one measured sweep per requested level, without counting the warm-up requests.")
    ok(len(entered) >= 10 and Counter(body["prompt"] for _, body in entered)["Dock pass"] >= 4,
       "Warm up each level and send repeated prompts as separate requests so cache reuse can be measured.")
    expected = capacity.capacity_plan(runs, 700, 4)
    plan = saved["plan"]
    expected_curve = expected.pop("curve")
    ok({key: plan.get(key) for key in expected} == pytest.approx(expected)
       and len(plan["curve"]) == len(expected_curve),
       "The written plan must follow from the observations saved in the same file.")
    for actual, row in zip(plan["curve"], expected_curve, strict=True):
        ok({key: actual.get(key) for key in row} == pytest.approx(row),
           "Each saved curve point must be reproducible from its raw measurements.")


# Observe filesystem operations in every rank, independent of the learner's trace.
CHECKPOINT_AUDIT = '''import json
import os
import sys

root = os.environ["R13_CHECKPOINT_DIR"]
log = os.environ["R13_AUDIT_LOG"]
rank = os.environ.get("RANK")


def inside(path):
    return isinstance(path, (str, bytes)) and os.path.commonpath(
        (root, os.path.abspath(os.fsdecode(path)))
    ) == root


def append(payload):
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(payload) + "\\n").encode())
    finally:
        os.close(fd)


def record(event, args):
    if event == "open":
        path, _, flags = args
        write_mask = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
        if not inside(path) or not flags & write_mask:
            return
        payload = [event, rank, os.fsdecode(path)]
    elif event == "os.rename" and (inside(args[0]) or inside(args[1])):
        payload = [event, rank, os.fsdecode(args[0]), os.fsdecode(args[1])]
    else:
        return
    append(payload)


if rank is not None:
    append(["worker", rank, os.getpid()])
    sys.addaudithook(record)
    import torch

    save = torch.save

    def observed_save(obj, f, *args, **kwargs):
        # The native zip writer can open a path without a Python open event.
        if isinstance(f, os.PathLike):
            target_path = os.fspath(f)
        else:
            target_path = getattr(f, "name", f)
        if inside(target_path):
            append(["open", rank, os.fsdecode(target_path)])
        return save(obj, f, *args, **kwargs)

    torch.save = observed_save
'''


@contextmanager
def launch(world, data, folder, observer, logname, *args):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(observer), str(ROOT))),
           "R13_AUDIT_LOG": str(folder / "audit.jsonl"),
           "R13_CHECKPOINT_DIR": str(folder / "checkpoints"),
           "GLOO_SOCKET_IFNAME": "lo0" if sys.platform == "darwin" else "lo", "OMP_NUM_THREADS": "1"}
    command = [
        sys.executable, "-m", "torch.distributed.run", "--nnodes=1", f"--nproc-per-node={world}",
        "--rdzv-backend=c10d", "--rdzv-endpoint=127.0.0.1:0", f"--rdzv-id={unique('r13')}",
        "--max-restarts=0", "-m", "experiments.distributed.train", "--data", str(data), "--epochs", "3",
        "--out", str(folder), "--seed", "77", *args,
    ]
    with (folder / logname).open("w", encoding="utf-8") as output:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=output, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(5)


def wait_exit(process, log, success):
    try:
        result = process.wait(timeout=60)
    except subprocess.TimeoutExpired:
        ok(False, f"The training job did not finish in time. All ranks must agree when to enter collectives.\n{log.read_text()[-1800:]}")
    ok((result == 0) is success, f"Expected {'a finished job' if success else 'a failed job after worker loss'}.\n"
       + log.read_text(encoding="utf-8")[-1800:])


def audit_events(folder):
    return [json.loads(line) for line in (folder / "audit.jsonl").read_text(encoding="utf-8").splitlines()]


def check_atomic(folder):
    checkpoint = folder / "checkpoints/latest.pt"
    audit = folder / "audit.jsonl"
    ok(audit.is_file() and checkpoint.is_file(), "Save rank-zero checkpoints in checkpoints/latest.pt.")
    events = [row for row in audit_events(folder) if row[0] != "worker"]
    publications = [row for row in events if row[0] == "os.rename" and Path(row[3]) == checkpoint]
    ok(len(publications) == 3 and all(e[1] == "0" and Path(e[2]).parent == checkpoint.parent
                                    and Path(e[2]) != checkpoint for e in publications),
       "Rank 0 must atomically publish one completed checkpoint per epoch from a sibling temporary file.")
    ok(all(rank == "0" and (event != "open" or Path(path) != checkpoint)
           for event, rank, path, *_ in events),
       "Only rank 0 should write checkpoint files, and no writer should open the published path for writing.")
    state = torch.load(checkpoint, weights_only=True, map_location="cpu")
    ok(state["next_epoch"] == 3, "A finished checkpoint must identify the next epoch to run.")
    return state


def check_training(rows, baseline, resumed, world):
    truth = {row["id"]: row for row in rows}
    n_batches = len(rows) // (world * 2)
    # A serial optimizer over one combined batch per step is independent of the learner's DDP.
    w = torch.tensor([0.25, -0.125], dtype=torch.float64, requires_grad=True)
    b = torch.zeros((), dtype=torch.float64, requires_grad=True)
    optimizer = torch.optim.SGD([w, b], lr=0.1, momentum=0.7)
    epoch_orders = set()
    for epoch in range(3):
        name = f"rank-{{}}-epoch-{epoch}.json"
        traces = [read_json(baseline / name.format(rank)) for rank in range(world)]
        epoch_orders.add(tuple(sample for trace in traces for batch in trace["batches"] for sample in batch))
        seen = Counter(sample for trace in traces for batch in trace["batches"] for sample in batch)
        ok(seen == Counter(truth.keys()), "Every epoch must cover each sample once across all ranks.")
        ok(all(len(trace["batches"]) == n_batches and all(len(batch) == 2 for batch in trace["batches"])
               for trace in traces), "Ranks need equally sized batches and matching numbers of steps.")
        losses = [[] for _ in traces]
        for step in range(n_batches):
            batch = [truth[sample] for trace in traces for sample in trace["batches"][step]]
            x = torch.tensor([r["x"] for r in batch], dtype=torch.float64)
            y = torch.tensor([r["y"] for r in batch], dtype=torch.float64)
            optimizer.zero_grad()
            errors = (x @ w + b - y).square()
            for rank, local in enumerate(errors.split(2)):
                losses[rank].append(local.mean().item())
            errors.mean().backward()
            optimizer.step()
        for rank, trace in enumerate(traces):
            recovered = read_json(resumed / name.format(rank))
            ok(recovered["batches"] == trace["batches"],
               "Resume must continue the same sample order as uninterrupted training for the given seed.")
            for field, expected in (("loss", sum(losses[rank]) / n_batches), ("weight", w.tolist()), ("bias", b.item())):
                ok(trace[field] == pytest.approx(expected, abs=1e-9, rel=0),
                   f"Epoch {epoch}, rank {rank}: {field} differs from a serial global batch. Check gradient synchronization.")
                ok(recovered[field] == pytest.approx(trace[field], abs=1e-9, rel=0),
                   f"Epoch {epoch}, rank {rank}: resumed {field} differs. A restart must preserve the optimizer and model state.")
    ok(len(epoch_orders) > 1, "Shard order must change between epochs so the optimizer sees different batches.")
    for folder in (baseline, resumed):
        state = check_atomic(folder)["model"]
        ok(state["weight"].flatten().tolist() == pytest.approx(w.tolist(), abs=1e-9, rel=0)
           and state["bias"].item() == pytest.approx(b.item(), abs=1e-9, rel=0),
           "The published model must contain the trained global parameters so the next job can use them.")


@pytest.mark.parametrize("world", [2, 3, 4])
def test_real_worker_loss_and_resume(tmp_path, world):
    ok((ROOT / "experiments/distributed/train.py").is_file(),
       "Missing experiments/distributed/train.py, the CPU worker launched by torchrun.")
    ok(dist.is_available() and dist.is_gloo_available(),
       "This Python build has no gloo backend. Use the local-ml CPU Compose profile from the guide.")
    observer = tmp_path / "observer"
    observer.mkdir()
    (observer / "sitecustomize.py").write_text(CHECKPOINT_AUDIT, encoding="utf-8")
    rng = random.Random(100 + world)
    rows = [dict(id=f"check-{world}-{i}", x=[rng.uniform(-1, 1), rng.uniform(-1, 1)], y=rng.uniform(-1, 1))
            for i in range(24)]
    data = tmp_path / "samples.json"
    data.write_text(json.dumps(rows), encoding="utf-8")
    baseline, resumed = tmp_path / "baseline", tmp_path / "restarted"
    baseline.mkdir()
    resumed.mkdir()
    with launch(world, data, baseline, observer, "run.log") as proc:
        wait_exit(proc, baseline / "run.log", success=True)
    with launch(world, data, resumed, observer, "paused.log", "--pause-after", "1") as proc:
        markers = [resumed / f"ready-rank-{rank}.json" for rank in range(world)]

        def all_ready_or_exited():
            return proc.poll() is not None or all(marker.is_file() and marker.read_text().endswith("\n")
                                                  for marker in markers)

        ready = wait_until(all_ready_or_exited, timeout=60, interval=0.1)
        ok(ready and proc.poll() is None, "All ranks must pause after the epoch checkpoint is published.\n"
           + (resumed / "paused.log").read_text()[-1800:])
        checkpoint = resumed / "checkpoints/latest.pt"
        before = checkpoint.read_bytes()
        old_traces = {path: (path.read_bytes(), path.stat().st_mtime_ns)
                      for path in resumed.glob("rank-*-epoch-0.json")}
        state = torch.load(checkpoint, weights_only=True)
        ok(state["next_epoch"] == 1, "The first checkpoint must resume at epoch 1.")
        pid = read_json(markers[-1])["pid"]
        ok(["worker", str(world - 1), pid] in audit_events(resumed),
           "Each ready marker must identify the live worker for its rank so the recovery drill hits the right process.")
        os.kill(pid, signal.SIGKILL)
        wait_exit(proc, resumed / "paused.log", success=False)
        ok(checkpoint.read_bytes() == before, "Worker loss must leave the last published checkpoint intact.")
    with launch(world, data, resumed, observer, "resumed.log", "--resume") as proc:
        wait_exit(proc, resumed / "resumed.log", success=True)
    ok(len(old_traces) == world and all((path.read_bytes(), path.stat().st_mtime_ns) == snapshot
                                       for path, snapshot in old_traces.items()),
       "Resume must preserve previous trace files instead of replaying committed epochs.")
    check_training(rows, baseline, resumed, world)
