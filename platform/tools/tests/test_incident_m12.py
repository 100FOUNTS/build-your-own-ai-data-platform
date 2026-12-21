"""Spoilers: this test includes the incident repair."""

import json
import shutil
import subprocess

import incident
import pytest
import yaml
from incidents import m12

NOTE = """## Impact
Some dispatch requests failed and one shift export was cut short.
## Timeline
The rollout stalled in the first shift and dispatch reported retries.
## Root cause
Readiness and liveness asked different questions than their endpoints answered.
The container's memory ceiling and termination time were too small.
## Fix
Keep requests away while warming and let active exports finish at shutdown.
## Prevention
Test the rollout while sending real requests and interrupting a replica.
"""


def test_m12_rollout_repair_and_reset(learning_dir):
    if not shutil.which("kubectl"):
        pytest.skip("kubectl is unavailable.")
    try:
        result = m12.kube("get", "--raw=/readyz", check=False)
    except subprocess.TimeoutExpired:
        pytest.skip("kind cluster plant is unreachable.")
    if result.returncode:
        pytest.skip("kind cluster plant is unavailable. Run make kind-up first.")

    incident.run("start", "12")
    folder = learning_dir / ".incidents/m12"
    marker = folder / "state.json"
    manifest = folder / "deployment.yaml"
    broken = manifest.read_text()
    try:
        with pytest.raises(ValueError, match="Write the incident note"):
            incident.run("check", "12")
        notes = learning_dir / "notes"
        notes.mkdir()
        note = notes / "incident_m12.md"
        note.write_text(NOTE)
        with pytest.raises(ValueError, match="restarted|Ready replica|Timed out"):
            incident.run("check", "12")

        fixed = yaml.safe_load(broken)
        pod = fixed["spec"]["template"]["spec"]
        container = pod["containers"][0]
        readiness = container.pop("readinessProbe")
        liveness = container.pop("livenessProbe")
        container["resources"]["limits"]["memory"] = "96Mi"
        pod["terminationGracePeriodSeconds"] = 12
        # Removing both probes can make a healthy-looking rollout that serves traffic too early.
        manifest.write_text(yaml.safe_dump(fixed))
        with pytest.raises(ValueError, match="both readiness and liveness"):
            incident.run("check", "12")

        readiness["httpGet"]["path"] = "/ready"
        liveness["httpGet"]["path"] = "/live"
        container.update(readinessProbe=readiness, livenessProbe=liveness)
        manifest.write_text(yaml.safe_dump(fixed))
        incident.run("check", "12")

        previous = json.loads(marker.read_text())
        incident.run("reset", "12")
        assert json.loads(marker.read_text())["namespace"] != previous["namespace"]
        old = m12.kube("get", "namespace", previous["namespace"], "--ignore-not-found", "-o", "json")
        assert not old.stdout.strip() or json.loads(old.stdout)["metadata"]["deletionTimestamp"]
        assert manifest.read_text() == broken
        assert note.read_text() == NOTE
    finally:
        m12.reset(json.loads(marker.read_text()))
