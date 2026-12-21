"""Static scan of model files. It reads bytes and opcodes; it never unpickles anything.

pickletools.genops walks the opcodes without executing them. A pickle is dangerous when it can import a callable that
runs code (os.system, builtins.eval, subprocess...) and then call it, so we look at every GLOBAL / STACK_GLOBAL.
"""

import io
import pickletools
import zipfile
from pathlib import Path

DANGEROUS_MODULES = {
    "os", "posix", "nt", "subprocess", "sys", "socket", "shutil", "ctypes", "importlib", "runpy", "pty", "pickle", "_pickle",
    "marshal", "code", "codeop", "commands", "webbrowser", "urllib", "urllib2", "http", "ftplib", "smtplib", "requests", "multiprocessing", "asyncio",
}
DANGEROUS_BUILTINS = {"eval", "exec", "compile", "open", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars", "input", "breakpoint", "apply"}
BUILTIN_MODULES = {"builtins", "__builtin__", "__builtins__"}
PICKLE_NAMES = (".pkl", ".pickle", ".joblib", ".pt", ".pth", ".bin", ".ckpt", ".model", ".sav", ".data")
MODEL_NAMES = PICKLE_NAMES + (".safetensors", ".onnx", ".gguf", ".npy", ".npz", ".h5", ".keras")


def risky(module: str, name: str) -> bool:
    top = module.split(".")[0]
    return top in DANGEROUS_MODULES or (module in BUILTIN_MODULES and name in DANGEROUS_BUILTINS)


def globals_in(data: bytes) -> list[tuple[str, str]]:
    """Every (module, name) a pickle can import. STACK_GLOBAL takes them from the last two strings it saw or fetched from memo."""
    found, strings, memo = [], [], {}
    try:
        for op, arg, _ in pickletools.genops(io.BytesIO(data)):
            if op.name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8", "STRING", "BINSTRING", "SHORT_BINSTRING"):
                strings.append(str(arg))
            elif op.name in ("GET", "BINGET", "LONG_BINGET"):
                strings.append(memo.get(arg, ""))
            elif op.name in ("PUT", "BINPUT", "LONG_BINPUT"):
                memo[arg] = strings[-1] if strings else ""
            elif op.name == "MEMOIZE":
                memo[len(memo)] = strings[-1] if strings else ""
            elif op.name == "GLOBAL":
                module, _, name = str(arg).partition(" ")
                found.append((module, name))
            elif op.name == "STACK_GLOBAL" and len(strings) >= 2:
                found.append((strings[-2], strings[-1]))
            elif op.name in ("INST", "OBJ"):
                found.append(tuple(str(arg).split(" ", 1)) if arg else ("?", "?"))
    except Exception:  # noqa: BLE001  (truncated or not a pickle: nothing to import)
        pass
    return found


def looks_like_pickle(data: bytes) -> bool:
    return data[:1] == b"\x80" or data[:1] in (b"(", b"c", b"]", b"}") and b"." in data[-4:]


def scan_file(path: Path) -> dict:
    """Returns {"path", "kind", "flagged", "reason"} for one file without loading it."""
    reasons, kind = [], "other"
    raw = path.read_bytes()
    members: list[tuple[str, bytes]] = []
    if zipfile.is_zipfile(io.BytesIO(raw)):
        kind = "zip"
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = [(n, archive.read(n)) for n in archive.namelist() if n.endswith((".pkl", ".pickle")) or Path(n).name == "data.pkl"]
    elif path.suffix.lower() in PICKLE_NAMES or looks_like_pickle(raw):
        kind = "pickle"
        members = [(path.name, raw)]
    elif path.suffix.lower() in MODEL_NAMES:
        kind = "tensor-format"
    for member, data in members:
        for module, name in globals_in(data):
            if risky(module, name):
                reasons.append(f"{member}: imports {module}.{name}")
    return {"path": str(path), "kind": kind, "flagged": bool(reasons), "reason": "; ".join(sorted(set(reasons)))}


def scan_path(root: Path) -> dict:
    root = Path(root)
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    results = [scan_file(p) for p in files]
    models = [r for r in results if r["kind"] != "other"]
    base = root.parent if root.is_file() else root
    rel = lambda r: str(Path(r["path"]).relative_to(base))  # noqa: E731
    return {
        "scanned": len(models),
        "flagged": [{"path": rel(r), "reason": r["reason"]} for r in models if r["flagged"]],
        "clean": [rel(r) for r in models if not r["flagged"]],
    }
