"""Spoilers: this test includes the incident repair."""

import subprocess

import incident
import learning
import pytest
from incidents import m09

NOTE = """\
## Impact
Repeated cards made it hard for operators to identify fresh alerts.
## Timeline
The card count increased after each interruption in wireless coverage.
## Root cause
Reconnects added subscriptions and asked for the entire alert history.
## Fix
Resume from the previously displayed event and clean up the subscription.
## Prevention
Exercise repeated disconnects and matching alert text in the client test.
"""

FIXED = """\
export function watchAlerts(feed, showAlert) {
  let lastEventId;
  const receive = (alert) => {
    showAlert(alert);
    lastEventId = alert.id;
  };
  const connect = () => feed.open(lastEventId);
  feed.on('alert', receive);
  feed.on('offline', connect);
  connect();
  return () => {
    feed.off('offline', connect);
    feed.off('alert', receive);
    feed.close();
  };
}
"""


def test_m09_reconnect_cleanup_and_reset(learning_dir):
    try:
        node = m09.node_binary()
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        pytest.skip(str(exc))
    incident.run("start", "9")
    folder = learning_dir / ".incidents/m09"
    alerts = folder / "alerts.mjs"
    original = alerts.read_text(encoding="utf-8")

    def replay():
        return subprocess.run(
            [node, "--test", "replay.test.mjs"], cwd=folder, capture_output=True, text=True, timeout=10
        )

    broken = replay()
    assert broken.returncode == 1
    assert broken.stdout.count("Alert shown west/81") > 1
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m09.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="Alerts did not resume"):
        incident.run("check", "9")

    # Text deduplication passes the supplied replay but hides distinct alerts with the same wording.
    text_dedupe = FIXED.replace(
        "  let lastEventId;", "  let lastEventId;\n  const seen = new Set();"
    ).replace(
        "    showAlert(alert);",
        "    if (!seen.has(alert.text)) showAlert(alert);\n    seen.add(alert.text);",
    )
    alerts.write_text(text_dedupe, encoding="utf-8")
    assert replay().returncode == 0
    with pytest.raises(ValueError, match="Alerts did not resume"):
        incident.run("check", "9")

    # Fixing either the cursor or listener cleanup alone still leaves the other failure.
    for partial in (
        FIXED.replace("feed.open(lastEventId)", "feed.open()"),
        FIXED.replace("    feed.off('alert', receive);\n", ""),
    ):
        alerts.write_text(partial, encoding="utf-8")
        with pytest.raises(ValueError, match="Alerts did not resume"):
            incident.run("check", "9")

    alerts.write_text(FIXED, encoding="utf-8")
    assert replay().returncode == 0
    incident.run("check", "9")
    assert learning.load()["modules"]["9"]["incident"]["result"] == "pass"

    incident.run("reset", "9")
    assert alerts.read_text(encoding="utf-8") == original
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="Alerts did not resume"):
        incident.run("check", "9")
