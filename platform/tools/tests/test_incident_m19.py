"""Spoilers: this self-test repairs the controller-swap mapping."""

import json

import incident
import pytest
from incidents import m19

NOTE = """## Impact
PLT01-P104 and PLT01-P107 were both misattributed, so the isolation result could not be trusted.
## Timeline
The controller was swapped before the field gauge test at 06:14.
## Root cause
The post-swap plate-to-input trace disagreed with the old map, and slot7 now reports psi.
## Fix
Match both slots to the commissioned plates and convert their engineering units to kPa.
## Prevention
Witness a distinct pressure step on each pump in the next change window and reconcile source records.
"""


def test_m19_replay_and_reset(learning_dir):
    incident.run("start", "19")
    folder = learning_dir / ".incidents/m19"
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m19.md"
    note.write_text(NOTE, encoding="utf-8")
    mapping = folder / "tag_map.json"

    with pytest.raises(ValueError, match="commissioned pump"):
        incident.run("check", "19")

    fixed = {
        "slot7.pressure": {"asset": "PLT01-P107", "unit": "kPa", "scale": 6.89476},
        "slot8.pressure": {"asset": "PLT01-P104", "unit": "kPa", "scale": 100},
    }
    mapping.write_text(json.dumps(fixed), encoding="utf-8")
    note.write_text(NOTE.replace("PLT01-P107", "the other pump"), encoding="utf-8")
    with pytest.raises(ValueError, match="both affected historian assets"):
        incident.run("check", "19")
    note.write_text(NOTE, encoding="utf-8")
    incident.run("check", "19")

    incident.run("reset", "19")
    assert note.read_text(encoding="utf-8") == NOTE
    assert json.loads(mapping.read_text(encoding="utf-8")) == m19.OLD_MAP
    with pytest.raises(ValueError, match="commissioned pump"):
        incident.run("check", "19")
