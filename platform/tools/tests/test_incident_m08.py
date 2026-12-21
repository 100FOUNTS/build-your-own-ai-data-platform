"""Spoilers: this test includes the incident repair and access log scope."""

import subprocess
import sys

import incident
import learning
import pytest

NOTE = """\
## Impact
The slice shows successful protected production requests from unintended audiences.
Affected request IDs: req-522, req-526, req-528
## Timeline
The first confirmed affected request in the slice was at 08:13:02 UTC.
## Root cause
Token validation checked the issuer but skipped the intended audience.
## Fix
Require the configured audience alongside the existing signature and claim checks.
## Prevention
Exercise supported and unsupported audiences at the API boundary before deployment.
"""


def test_m08_session_validation_scope_and_reset(learning_dir):
    pytest.importorskip("jwt")
    pytest.importorskip("cryptography")
    incident.run("start", "8")
    folder = learning_dir / ".incidents/m08"
    policy = folder / "policy.py"
    original = policy.read_text(encoding="utf-8")

    def review():
        return subprocess.run(
            [sys.executable, "-B", "review.py"], cwd=folder, capture_output=True, text=True, timeout=10
        )

    replay = review()
    assert replay.returncode == 1
    assert "training-portal session: expected 401, got 200" in replay.stdout
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "8")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m08.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="expected test sessions"):
        incident.run("check", "8")

    # Blocking the report's user or the example session changes the replay but misses fresh sessions.
    for claim, value in (("sub", "maya"), ("jti", "session-17")):
        attempt = original.replace("        jwt.decode(", "        claims = jwt.decode(").replace(
            "    return 200", f"    return 401 if claims.get({claim!r}) == {value!r} else 200"
        )
        policy.write_text(attempt, encoding="utf-8")
        assert review().returncode == 0
        with pytest.raises(ValueError, match="expected test sessions"):
            incident.run("check", "8")

    fixed = original.replace(
        '            options={"require": ["exp", "iss", "sub"], "verify_aud": False},',
        '            audience=settings["audience"],\n'
        '            options={"require": ["exp", "iss", "sub", "aud"]},',
    )
    policy.write_text(fixed, encoding="utf-8")
    for wrong_scope in ("req-522, req-526", "req-522, req-526, req-528, req-523"):
        note.write_text(NOTE.replace("req-522, req-526, req-528", wrong_scope), encoding="utf-8")
        with pytest.raises(ValueError, match="affected request IDs"):
            incident.run("check", "8")
    note.write_text(NOTE, encoding="utf-8")
    assert review().returncode == 0
    incident.run("check", "8")
    assert learning.load()["modules"]["8"]["incident"]["result"] == "pass"

    incident.run("reset", "8")
    assert policy.read_text(encoding="utf-8") == original
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="expected test sessions"):
        incident.run("check", "8")
