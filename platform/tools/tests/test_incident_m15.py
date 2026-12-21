"""Spoilers: this test includes the incident repair."""

import json

import incident
import pytest
from incidents import m15

NOTE = """## Impact
Receiving undercounted parts and showed damaged descriptions after the batch ran.
## Timeline
The overnight receipt ran before the receiving clerk counted the stock.
## Root cause
The newer dialect contains Windows-1252 text and quantities in cartons.
## Fix
Validate each dialect and use the item master for carton sizes.
## Prevention
Check a quoted description and both units in the receiving regression test.
"""

FIXED = '''import csv
import io
import json
import sys
from pathlib import Path


def receive(path, master):
    with master.open(encoding="utf-8", newline="") as stream:
        packs = {row["sku"]: int(row["pieces_per_carton"]) for row in csv.DictReader(stream)}
    raw = path.read_bytes()
    dialects = {
        b"sku,description,quantity,uom": (",", "utf-8"),
        b"sku;description;quantity;uom": (";", "cp1252"),
    }
    delimiter, encoding = dialects[raw.splitlines()[0]]
    rows = csv.DictReader(io.StringIO(raw.decode(encoding), newline=""), delimiter=delimiter, strict=True)
    inventory = []
    for row in rows:
        sku = row["sku"]
        size = {"EA": 1, "CT": packs[sku]}[row["uom"]]
        quantity = int(row["quantity"])
        if quantity < 0 or None in row:
            raise ValueError("Invalid receipt line")
        inventory.append({"sku": sku, "description": row["description"], "pieces": quantity * size})
    return inventory


if __name__ == "__main__":
    try:
        print(json.dumps(receive(Path(sys.argv[1]), Path(sys.argv[2]))))
    except (KeyError, IndexError, TypeError, OSError, ValueError, csv.Error) as exc:
        sys.exit(f"Receipt rejected: {exc}")
'''


def test_m15_receipts_and_reset(learning_dir):
    incident.run("start", "15")
    folder = learning_dir / ".incidents/m15"
    nightly, master = folder / "nightly.csv", folder / "item_master.csv"
    program = folder / "receive.py"

    def nightly_quantities():
        result = m15.receive(folder, nightly, master)
        assert result.returncode == 0
        return [row["pieces"] for row in json.loads(result.stdout)]

    assert nightly_quantities() == [5, 2, 7]
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m15.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="convert each line"):
        incident.run("check", "15")

    # A one-file repair can pass the visible receipt while miscounting the next shipment.
    shortcut = m15.RECEIVE.replace(
        '"pieces": int(row["quantity"])',
        '"pieces": int(row["quantity"]) * {"VT-311": 6, "VT-612": 12}.get(row["sku"], 1)',
    )
    program.write_text(shortcut, encoding="utf-8")
    assert nightly_quantities() == [30, 24, 7]
    with pytest.raises(ValueError, match="convert each line"):
        incident.run("check", "15")

    # Treating an unfamiliar unit as eaches must fail even after valid files work.
    shortcut = FIXED.replace('{"EA": 1, "CT": packs[sku]}[row["uom"]]', '{"CT": packs[sku]}.get(row["uom"], 1)')
    program.write_text(shortcut, encoding="utf-8")
    with pytest.raises(ValueError, match="no partial inventory"):
        incident.run("check", "15")

    program.write_text(FIXED, encoding="utf-8")
    assert nightly_quantities() == [30, 24, 7]
    incident.run("check", "15")
    incident.run("reset", "15")
    assert note.read_text(encoding="utf-8") == NOTE
    assert nightly_quantities() == [5, 2, 7]
    with pytest.raises(ValueError, match="convert each line"):
        incident.run("check", "15")
