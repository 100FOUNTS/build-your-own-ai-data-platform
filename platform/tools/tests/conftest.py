"""Fixtures for the repository tools. Some incident tests contain spoilers."""

import sys
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS_DIR), str(TOOLS_DIR.parent)]

import learning  # noqa: E402
import modes  # noqa: E402


@pytest.fixture
def learning_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(learning, "LEARNING_FILE", tmp_path / "learning.json")
    monkeypatch.setattr(modes, "MODES_FILE", tmp_path / "modes.json")
    return tmp_path
