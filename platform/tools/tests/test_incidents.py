"""Test incident discovery, the scenario interface and the shared lifecycle."""

import inspect
import sys
from importlib import import_module
from types import SimpleNamespace

import incident
import learning
import pytest

NOTE = """## Impact
The test fixture could not start successfully.
## Timeline
The first check caught the missing marker just after startup.
## Root cause
The fixture had an invalid example value in its marker.
## Fix
Write the expected marker into the temporary test folder.
## Prevention
Cover startup and reset in the automated fixture test.
"""


def test_scenarios_discovered():
    assert incident.discover_scenarios()


@pytest.mark.parametrize("name", incident.discover_scenarios().values())
def test_scenario_interface_and_spoiler_warning(name):
    scenario = import_module(name)
    assert (inspect.getdoc(scenario) or "").lower().startswith("spoilers:")
    assert isinstance(scenario.SYMPTOM, str) and scenario.SYMPTOM.strip()
    assert isinstance(scenario.WHERE, str) and scenario.WHERE.strip()
    assert isinstance(scenario.SERVICES, tuple)
    assert all(isinstance(item, str) and item.strip() for item in scenario.SERVICES)
    inspect.signature(scenario.start).bind(None)
    inspect.signature(scenario.check).bind(None, {}, {})
    if hasattr(scenario, "reset"):
        inspect.signature(scenario.reset).bind({})


@pytest.mark.parametrize("has_reset", [True, False])
def test_framework_records_and_resets(learning_dir, monkeypatch, capsys, has_reset):
    directory = learning_dir / "plugins"
    directory.mkdir()
    (directory / "m99.py").touch()
    (directory / "m9.py").touch()
    (directory / "mXX.py").touch()
    monkeypatch.setattr(incident, "SCENARIO_DIR", directory)
    assert incident.discover_scenarios() == {"99": "incidents.m99"}
    starts = []
    resets = []

    def start(folder):
        starts.append(folder)
        return {"start": len(starts)}

    def check(folder, state, note):
        assert folder == starts[-1]
        assert state == {"start": len(starts)}
        assert "expected marker" in note["fix"]

    scenario = SimpleNamespace(
        SYMPTOM="Example symptom.", WHERE="Example sandbox.", SERVICES=(), start=start, check=check
    )
    if has_reset:
        scenario.reset = resets.append
    monkeypatch.setitem(sys.modules, "incidents.m99", scenario)

    with pytest.raises(ValueError, match="make incident N=99"):
        incident.run("check", "99")
    with pytest.raises(ValueError, match="available for N=99"):
        incident.run("start", "9")
    incident.run("start", "99")
    marker = learning_dir / ".incidents/m99/state.json"
    state = marker.read_text()
    incident.run("start", "99")
    assert state == marker.read_text()
    assert "Example symptom." in capsys.readouterr().out
    assert learning.load()["modules"]["99"]["incident"]["result"] == "started"
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m99.md"
    note.write_text("## Impact\nTODO\n")
    with pytest.raises(ValueError, match="concrete observations"):
        incident.run("check", "99")
    assert learning.load()["modules"]["99"]["incident"]["result"] == "fail"
    note.write_text(NOTE)
    incident.run("check", "99")
    assert learning.load()["modules"]["99"]["incident"]["result"] == "pass"
    incident.run("reset", "99")
    assert resets == ([{"start": 1}] if has_reset else [])
    assert marker.read_text() != state
    assert note.read_text() == NOTE
    assert learning.load()["modules"]["99"]["incident"]["result"] == "started"
    assert not learning.passed(learning.load()["modules"]["99"])
