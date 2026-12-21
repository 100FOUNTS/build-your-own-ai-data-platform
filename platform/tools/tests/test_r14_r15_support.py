"""Self-tests for the challenge fixtures and their local entry points."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from catalog import EDGE, EXERCISES, INTEGRATION
from paths import COMPLETE_ORDER

ROOT = Path(__file__).resolve().parents[3]


def test_challenge_registration():
    assert EXERCISES["R14"].area == EDGE and EXERCISES["R14"].extends == (17,)
    assert EXERCISES["R15"].area == INTEGRATION and EXERCISES["R15"].extends == (14,)
    assert COMPLETE_ORDER.index("17") < COMPLETE_ORDER.index("R14")
    assert COMPLETE_ORDER.index("14") < COMPLETE_ORDER.index("R15")
    assert EXERCISES["R5"].owns("ml/boost_compare.py")


def test_seal_fixture_cli_is_reproducible_and_separates_review(tmp_path):
    generator = ROOT / "platform/vision/seals.py"

    def capture(name, *args):
        file = tmp_path / f"{name}.npz"
        subprocess.run([sys.executable, str(generator), "--out", str(file), *args], check=True, timeout=30)
        with np.load(file, allow_pickle=False) as data:
            return {key: data[key] for key in data}

    training = capture("train", "--seed", "22", "--training")
    replay = capture("replay", "--seed", "22", "--training")
    assert training.keys() == replay.keys()
    for key, value in training.items():
        assert np.array_equal(value, replay[key])
    train, val = training["train_images"], training["val_images"]
    assert train.shape == (2000, 48, 48) and val.shape == (160, 48, 48)
    assert train.dtype == val.dtype == np.uint8
    assert not ({im.tobytes() for im in train} & {im.tobytes() for im in val})
    assert set(training["train_labels"]) == set(training["val_labels"]) == {0, 1}
    for condition in ("unknown", "blurred"):
        preview = capture(condition, "--seed", "31", "--condition", condition, "--count", "16")
        assert preview["images"].shape == (16, 48, 48)
        assert np.array_equal(preview["labels"], np.full(16, -1))


def test_c4_parser_returns_relationships_and_rejects_bad_source(tmp_path):
    folder = ROOT / "platform/architecture"
    node = shutil.which("node")
    if node is None or not (folder / "node_modules/@mermaid-js/diagram-c4").is_dir():
        pytest.skip("Run make architecture-tools to verify the pinned Mermaid parser.")
    diagram = tmp_path / "fixture.mmd"
    diagram.write_text(
        'C4Container\nSystem_Boundary(sample, "Sample") {\n'
        '    Container(worker, "Worker", "Python")\n'
        '    ContainerDb(cache, "Cache", "SQLite")\n'
        '}\nRel(worker, cache, "Reads snapshot")\n',
        encoding="utf-8",
    )
    cmd = [node, str(folder / "parse_c4.mjs"), str(diagram)]
    result = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30)
    parsed = json.loads(result.stdout)
    assert parsed["kind"] == "C4Container"
    assert {"alias": "cache", "type": "container_db", "parentBoundary": "sample"} in parsed["shapes"]
    assert parsed["relations"] == [{"from": "worker", "to": "cache"}]
    diagram.write_text('C4Container\nRel(worker, "unterminated\n', encoding="utf-8")
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=30)
    assert result.returncode != 0 and "fixture.mmd" in result.stderr
