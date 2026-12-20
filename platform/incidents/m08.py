"""Spoilers: this module builds and verifies the token-validation incident."""

import csv
import importlib.util
import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

SYMPTOM = (
    "IAM ticket: a training-portal session got a successful response from the production maintenance API. "
    "Security needs a repair and the affected request IDs from the retained log slice."
)
WHERE = "In .incidents/m08, review access.csv and run uv run python review.py."
SERVICES = ()

POLICY = """\
import jwt


def request_status(token, public_key, settings):
    try:
        jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            issuer=settings["issuer"],
            options={"require": ["exp", "iss", "sub"], "verify_aud": False},
        )
    except jwt.InvalidTokenError:
        return 401
    return 200
"""

REVIEW = """\
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from policy import request_status

settings = json.loads(Path("settings.json").read_text(encoding="utf-8"))
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
for audience, session, expected in (
    (settings["audience"], "session-28", 200), ("training-portal", "session-17", 401)
):
    token = jwt.encode(
        {"aud": audience, "iss": settings["issuer"], "sub": "maya" if expected == 401 else "ira", "jti": session,
         "exp": datetime.now(UTC) + timedelta(minutes=2)},
        key,
        algorithm="RS256",
    )
    actual = request_status(token, key.public_key(), settings)
    print(f"Synthetic {audience} session: expected {expected}, got {actual}")
    if actual != expected:
        raise SystemExit(1)
"""

SETTINGS = {
    "issuer": "https://identity.example.invalid/maintenance",
    "audience": "reliability-api",
}
LOG_COLUMNS = (
    "request_id",
    "utc",
    "service",
    "route",
    "protected",
    "status",
    "subject",
    "audiences",
    "session",
)
LOG_ROWS = (
    ("req-520", "08:12:11", "production", "/assets", "yes", 200, "ira", "reliability-api", "session-28"),
    ("req-521", "08:12:44", "training", "/assets", "yes", 200, "maya", "training-portal", "session-17"),
    ("req-522", "08:13:02", "production", "/assets", "yes", 200, "maya", "training-portal", "session-17"),
    ("req-523", "08:13:14", "production", "/health", "no", 200, "maya", "training-portal", "session-17"),
    (
        "req-524",
        "08:14:30",
        "production",
        "/work-orders",
        "yes",
        403,
        "oliver",
        "training-portal",
        "session-29",
    ),
    (
        "req-525",
        "08:16:49",
        "production",
        "/assets",
        "yes",
        200,
        "maya",
        "reliability-api|training-portal",
        "session-40",
    ),
    (
        "req-526",
        "08:17:01",
        "production",
        "/work-orders",
        "yes",
        201,
        "oliver",
        "training-portal",
        "session-29",
    ),
    ("req-527", "08:18:50", "production", "/assets", "yes", 401, "nina", "parts-catalog", "session-55"),
    ("req-528", "08:19:03", "production", "/assets", "yes", 200, "nina", "parts-catalog", "session-56"),
    ("req-529", "08:19:18", "production", "/health", "no", 200, "", "", ""),
    ("req-530", "08:20:25", "production", "/work-orders", "yes", 204, "ira", "reliability-api", "session-28"),
)


def start(folder: Path) -> dict:
    if not all(importlib.util.find_spec(name) for name in ("jwt", "cryptography")):
        raise ValueError("Use the course's Python environment with PyJWT and cryptography installed.")
    (folder / "policy.py").write_text(POLICY, encoding="utf-8")
    (folder / "review.py").write_text(REVIEW, encoding="utf-8")
    (folder / "settings.json").write_text(json.dumps(SETTINGS, indent=2) + "\n", encoding="utf-8")
    with (folder / "access.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(LOG_COLUMNS)
        writer.writerows(LOG_ROWS)
    return {}


def check_scope(note: dict[str, str]) -> None:
    lines = re.findall(r"^Affected request IDs:[ \t]*([^\n]*)$", note["impact"], re.MULTILINE)
    reported = re.split(r"[\s,]+", lines[0].strip()) if len(lines) == 1 else []
    expected = {
        request_id
        for request_id, _, service, _, protected, status, _, audiences, _ in LOG_ROWS
        if service == "production"
        and protected == "yes"
        and 200 <= status < 300
        and SETTINGS["audience"] not in audiences.split("|")
    }
    if len(reported) != len(expected) or set(reported) != expected:
        raise ValueError("Recheck the affected request IDs in Impact against the scope of the access log.")


PROBE = """\
import json
import sys

from policy import request_status

settings, public_key, cases = json.load(sys.stdin)
print(json.dumps([request_status(token, public_key.encode(), settings) for token in cases]))
"""


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    check_scope(note)
    label = uuid4().hex
    settings = {**SETTINGS, "audience": f"reliability-{label}"}
    audience = settings["audience"]
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    unknown_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    now = datetime.now(UTC)
    claims = {"iss": settings["issuer"], "sub": "maya", "aud": audience, "exp": now + timedelta(minutes=2)}
    cases = [
        (claims, key, 200),
        ({**claims, "aud": ["training-portal", audience]}, key, 200),
        ({**claims, "aud": "training-portal", "jti": label}, key, 401),
        ({**claims, "aud": [f"parts-{label}"], "sub": f"worker-{label}"}, key, 401),
        ({**claims, "aud": f"{audience}-other"}, key, 401),
        ({k: v for k, v in claims.items() if k != "aud"}, key, 401),
        ({**claims, "exp": now - timedelta(minutes=1)}, key, 401),
        ({**claims, "iss": "https://other.example.invalid"}, key, 401),
        (claims, unknown_key, 401),
    ]
    tokens = [jwt.encode(body, signer, algorithm="RS256") for body, signer, _ in cases]
    result = subprocess.run(
        [sys.executable, "-B", "-c", PROBE],
        cwd=folder,
        input=json.dumps([settings, public_key.decode("ascii"), tokens]),
        encoding="utf-8",
        capture_output=True,
        check=False,
        timeout=15,
    )
    try:
        observed = json.loads(result.stdout)
    except ValueError:
        observed = None
    if result.returncode or observed != [status for _, _, status in cases]:
        raise ValueError("The repaired validator did not accept and reject the expected test sessions.")
