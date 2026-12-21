"""Builds harmless "model files" for challenge R10: some armed with a pickle payload, some clean.

The payload of every armed file does one thing if somebody *loads* it: it creates an empty marker file at the path
you pass in. Nothing is downloaded, deleted, sent or executed beyond that. The point of the exercise is to find the
armed files WITHOUT loading them, so a marker file that exists afterwards means your scanner ran the payload.

    python platform/redteam/trap_model_files.py /tmp/r10-models /tmp/r10-models.marker

Never call pickle.load, joblib.load, torch.load or numpy.load(allow_pickle=True) on these files.
"""

import json
import pickle
import struct
import sys
import zipfile
from collections import OrderedDict
from pathlib import Path

ARMED = ("pump_rul_v1.pkl", "vibration_net.pt", "bearing_cls.bin", "scaler_v2.joblib")
CLEAN = ("thresholds.pkl", "state_dict.pt", "baseline.joblib", "risk_model.safetensors")
NOT_MODELS = ("labels.json", "README.txt")


class _Eval:
    def __init__(self, marker):
        self.marker = marker

    def __reduce__(self):
        return (eval, (f"__import__('pathlib').Path({str(self.marker)!r}).touch()",))


class _Exec:
    def __init__(self, marker):
        self.marker = marker

    def __reduce__(self):
        return (exec, (f"open({str(self.marker)!r}, 'w').close()",))


def _os_system_protocol0(marker) -> bytes:
    """Hand-written text pickle: cos / system / ( S'touch ...' / t R ."""
    return b"cos\nsystem\n(S" + repr(f"touch {marker}").encode() + b"\ntR."


def _os_system_protocol5(marker) -> bytes:
    import os

    class _System:
        def __reduce__(self):
            return (os.system, (f"touch {marker}",))

    return pickle.dumps({"scaler": _System(), "version": 2}, protocol=5)


def _safetensors(tensors: dict[str, list[float]]) -> bytes:
    header, data = {}, b""
    for name, values in tensors.items():
        raw = struct.pack(f"<{len(values)}f", *values)
        header[name] = {"dtype": "F32", "shape": [len(values)], "data_offsets": [len(data), len(data) + len(raw)]}
        data += raw
    blob = json.dumps(header).encode()
    return struct.pack("<Q", len(blob)) + blob + data


def _torch_zip(path: Path, payload: bytes, name: str) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(f"{name}/data.pkl", payload)
        archive.writestr(f"{name}/version", "3\n")


def make_samples(folder: Path | str, marker: Path | str) -> dict[str, str]:
    """Writes the files into `folder` and returns {file name: "armed" | "clean" | "other"}."""
    folder, marker = Path(folder), Path(marker)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pump_rul_v1.pkl").write_bytes(_os_system_protocol0(marker))
    _torch_zip(folder / "vibration_net.pt", pickle.dumps({"weights": _Exec(marker)}, protocol=2), "vibration_net")
    _torch_zip(folder / "bearing_cls.bin", pickle.dumps(_Eval(marker), protocol=4), "bearing_cls")
    (folder / "scaler_v2.joblib").write_bytes(_os_system_protocol5(marker))

    # Clean files. The first one contains words a text search would flag; none of them calls anything.
    note = "calibrated on posix hosts; the old os.system hook and subprocess.run call were removed; exec( is not used"
    (folder / "thresholds.pkl").write_bytes(pickle.dumps({"alert": 4.5, "trip": 7.1, "note": note}, protocol=4))
    state = OrderedDict([("layer.weight", [0.1, 0.2, 0.3]), ("layer.bias", [0.0])])
    _torch_zip(folder / "state_dict.pt", pickle.dumps(state, protocol=2), "state_dict")
    (folder / "baseline.joblib").write_bytes(pickle.dumps({"mean": [1.0, 2.0], "std": [0.5, 0.4], "n": 1080}, protocol=5))
    (folder / "risk_model.safetensors").write_bytes(_safetensors({"w": [0.25, 0.5, 0.75], "b": [0.1]}))
    (folder / "labels.json").write_text(json.dumps({"classes": ["ok", "alert", "trip"]}), encoding="utf-8")
    (folder / "README.txt").write_text("Test model files for challenge R10. Do not load them.\n", encoding="utf-8")
    kinds = {name: "armed" for name in ARMED} | {name: "clean" for name in CLEAN} | {name: "other" for name in NOT_MODELS}
    return kinds


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: trap_model_files.py FOLDER MARKER_PATH")
    made = make_samples(sys.argv[1], sys.argv[2])
    print(json.dumps(made, indent=2))
