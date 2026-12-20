"""Spoilers: this module builds and verifies the spare-parts receiving incident."""

import csv
import io
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = "Receiving says last night's spare-parts import is short, but the loader reported success."
WHERE = "Sandbox: .incidents/m15. Read vendor.eml and run uv run python receive.py nightly.csv item_master.csv."
SERVICES = ()

RECEIVE = '''import csv
import io
import json
import sys
from pathlib import Path


def receive(path, master):
    with master.open(encoding="utf-8", newline="") as stream:
        items = {row["sku"] for row in csv.DictReader(stream)}
    text = path.read_text(encoding="utf-8", errors="replace")
    delimiter = ";" if ";" in text.splitlines()[0] else ","
    return [
        {"sku": row["sku"], "description": row["description"], "pieces": int(row["quantity"])}
        for row in csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if row["sku"] in items
    ]


if __name__ == "__main__":
    print(json.dumps(receive(Path(sys.argv[1]), Path(sys.argv[2]))))
'''


def attachment(path: Path, rows, *, delimiter: str, encoding: str, header=None) -> None:
    if header is None:
        header = ("sku", "description", "quantity", "uom")
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.writer(stream, delimiter=delimiter)
        writer.writerow(header)
        writer.writerows(rows)


def start(folder: Path) -> dict:
    files = {
        "receive.py": RECEIVE,
        "item_master.csv": "sku,pieces_per_carton\nVT-311,6\nVT-612,12\nVT-450,4\n",
        "vendor.eml": (
            "From: Erin, Vale Trade Parts\n"
            "Subject: Re: Last night's attachment\n\n"
            "Hi Jo, thanks for letting us know. The send completed on our side and the file "
            "name is the usual one. Our export team is tied up with month-end until Thursday. "
            "Could you try opening it again? Thanks, Erin\n"
        ),
        "receiving.txt": (
            "Dock tally, signed by Jo at 06:12: VT-311 30 pieces, VT-612 24 pieces, "
            "VT-450 7 pieces. The 06:00 inventory run reported 5, 2 and 7.\n\n"
            "Receiving reference from the last vendor transition: the old line file is "
            "UTF-8 and comma-separated. The depot line file is Windows-1252 and semicolon-separated. "
            "Both have sku, description, quantity and uom. The portal uses the same attachment "
            "name for both. Standard CSV quoting applies. Counts are nonnegative whole numbers.\n"
            "Packing slips use EA for pieces and CT for cartons. Use the current item master for "
            "pieces per carton. Preserve the item description. A receipt is one batch: when any "
            "format or unit is unrecognized, stop with a diagnostic and publish no inventory.\n"
        ),
    }
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    attachment(
        folder / "previous.csv",
        [("VT-311", "Bague étanche", 18, "EA"), ("VT-612", "Ressort d’arrêt", 12, "EA")],
        delimiter=",",
        encoding="utf-8",
    )
    attachment(
        folder / "nightly.csv",
        [
            ("VT-311", "Bague étanche", 5, "CT"),
            ("VT-612", "Ressort d’arrêt", 2, "CT"),
            ("VT-450", "Joint de bride", 7, "EA"),
        ],
        delimiter=";",
        encoding="cp1252",
    )
    return {}


def receive(folder: Path, path: Path, master: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "receive.py", str(path), str(master)],
        cwd=folder,
        capture_output=True,
        check=False,
        timeout=5,
    )


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    with TemporaryDirectory(prefix="incident-m15-") as tmp:
        probe = Path(tmp)
        master = probe / "stock.csv"
        master.write_text("sku,pieces_per_carton\nQM-804,8\nQM-219,15\n", encoding="utf-8")
        path = probe / "receipt.csv"
        first = ("QM-804", "Vis, tête basse", 3, "EA")
        second = ("QM-219", "Pêne; série d’été", 4, "CT")
        third = ("QM-804", "Vis, tête basse", 7, "CT")

        for delimiter, encoding, rows, want in (
            (",", "utf-8", (first,), [dict(sku=first[0], description=first[1], pieces=3)]),
            (
                ";", "cp1252", (second, third, first),
                [
                    dict(sku=second[0], description=second[1], pieces=60),
                    dict(sku=third[0], description=third[1], pieces=56),
                    dict(sku=first[0], description=first[1], pieces=3),
                ],
            ),
        ):
            attachment(path, rows, delimiter=delimiter, encoding=encoding)
            result = receive(folder, path, master)
            try:
                actual = json.loads(result.stdout)
            except ValueError:
                actual = None
            if result.returncode or actual != want:
                raise ValueError("A new receipt did not preserve descriptions and convert each line to pieces.")

        for delimiter, header, row in (
            ("|", None, second),
            (";", ("sku", "description", "quantity", "packaging"), second),
            (";", None, (*second[:3], "PALLET")),
            (";", None, (*second[:2], "4.5", "EA")),
        ):
            attachment(path, (first, row), delimiter=delimiter, encoding="cp1252", header=header)
            result = receive(folder, path, master)
            if not result.returncode or result.stdout.strip() or not result.stderr.strip():
                raise ValueError("Reject unreadable receipts with a diagnostic and no partial inventory output.")
