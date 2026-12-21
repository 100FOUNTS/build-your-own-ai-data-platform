"""Install the pinned Temporal CLI for offline module 21 checks."""

from __future__ import annotations

import hashlib
import io
import os
import platform
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

CLI_VERSION = "1.10.1"
CLI_PATH = Path(__file__).resolve().parents[2] / ".tools" / f"temporal-{CLI_VERSION}" / "temporal"
CHECKSUMS = {
    ("Darwin", "x86_64"): ("darwin_amd64", "8ec6c513ad2177de4eb15d2cb17a4fe5070e6078afd7f80bdfcc37fae459d3c4"),
    ("Darwin", "arm64"): ("darwin_arm64", "94f7f982b26438e8abbde6000ba471b694be6a2413b31f6162f87a9f9c48c738"),
    ("Linux", "x86_64"): ("linux_amd64", "4c1500e2ce2d4de136e5fe8852d9b7f82eb62f19b6b383b3e0c040519a9d20b1"),
    ("Linux", "aarch64"): ("linux_arm64", "2f748e9411b37c9cabb57f1f08e37765388c12b5534432c7aea28b593df9145d"),
}


def main() -> None:
    if CLI_PATH.is_file() and os.access(CLI_PATH, os.X_OK):
        print(CLI_PATH)
        return
    target = CHECKSUMS.get((platform.system(), platform.machine()))
    if target is None:
        raise SystemExit("Use macOS or Linux on arm64/x86-64, or Linux through WSL2.")
    archive, checksum = target
    base = "https://github.com/temporalio/cli/releases/download"
    with urlopen(f"{base}/v{CLI_VERSION}/temporal_cli_{CLI_VERSION}_{archive}.tar.gz", timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise SystemExit("The downloaded Temporal CLI does not match the pinned release checksum.")
    CLI_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as package:
        binary = package.extractfile("temporal")
        if binary is None:
            raise SystemExit("The Temporal CLI archive has no executable.")
        with binary, tempfile.NamedTemporaryFile(dir=CLI_PATH.parent, delete=False) as temporary:
            temp_path = Path(temporary.name)
            try:
                temporary.write(binary.read())
                temporary.flush()
                temp_path.chmod(0o755)
                temp_path.replace(CLI_PATH)
            finally:
                temp_path.unlink(missing_ok=True)
    print(CLI_PATH)


if __name__ == "__main__":
    main()
