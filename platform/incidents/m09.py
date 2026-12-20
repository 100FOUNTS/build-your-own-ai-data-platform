"""Spoilers: this module builds and verifies the alert reconnection incident."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = (
    "Control room chat: every time the Wi-Fi drops, old alerts come back and new ones show up "
    "several times. By the end of the round the alerts tab is sluggish."
)
WHERE = "In .incidents/m09, run node --test replay.test.mjs with Node.js 20 or newer."
SERVICES = ()

CLIENT = """\
export function watchAlerts(feed, showAlert) {
  let receive;

  function connect() {
    receive = (alert) => showAlert(alert);
    feed.on('alert', receive);
    feed.open();
  }

  feed.on('offline', connect);
  connect();

  return () => {
    feed.off('offline', connect);
    feed.off('alert', receive);
    feed.close();
  };
}
"""

FEED = """\
import { EventEmitter } from 'node:events';

// A small stand-in for the alert feed. Event IDs are opaque strings.
export class Feed extends EventEmitter {
  constructor() {
    super();
    this.history = [];
    this.opens = [];
    this.online = false;
  }

  open(lastEventId) {
    this.opens.push(lastEventId);
    this.online = true;
    const last = this.history.findIndex(({ id }) => id === lastEventId);
    for (const alert of this.history.slice(last + 1)) {
      this.emit('alert', { ...alert });
    }
  }

  close() {
    this.online = false;
  }

  publish(id, text) {
    const alert = { id, text };
    this.history.push(alert);
    if (this.online) this.emit('alert', { ...alert });
  }

  dropWhile(id, text) {
    this.close();
    this.publish(id, text);
    this.emit('offline');
  }
}
"""

REPLAY = """\
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Feed } from './feed.mjs';
import { watchAlerts } from './alerts.mjs';

test('alerts after the Wi-Fi drops twice', () => {
  const feed = new Feed();
  const displayed = [];
  const close = watchAlerts(feed, ({ id, text }) => {
    displayed.push(id);
    console.log('Alert shown', id, text);
  });
  try {
    feed.publish('west/81', 'P214 sensor needs review');
    feed.dropWhile('west/82', 'P708 sensor needs review');
    feed.dropWhile('west/83', 'P214 inspection scheduled');
    console.log('Cards displayed', displayed.length);
    assert.deepEqual(displayed, ['west/81', 'west/82', 'west/83']);
  } finally {
    close();
  }
});
"""

PROBE = """\
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { test } from 'node:test';
import { Feed } from './feed.mjs';

const { watchAlerts } = await import(process.env.INCIDENT_M09_CLIENT);

test('resume after each drop and release the subscription on close', () => {
  const feed = new Feed();
  const displayed = [];
  const close = watchAlerts(feed, (alert) => displayed.push(alert));
  const alertListeners = feed.listenerCount('alert');
  const offlineListeners = feed.listenerCount('offline');
  let previous;
  const expected = [];
  const text = 'North bay vibration alert';
  for (let i = 0; i < 8; i += 1) {
    const live = randomUUID();
    const missed = randomUUID();
    feed.publish(live, text);
    feed.dropWhile(missed, text);
    expected.push({ id: live, text }, { id: missed, text });
    assert.equal(feed.opens.length, i + 2);
    assert.equal(feed.opens.at(-1), live);
    assert.deepEqual(displayed, expected);
    assert.equal(feed.listenerCount('alert'), alertListeners);
    assert.equal(feed.listenerCount('offline'), offlineListeners);
    previous = missed;
  }

  feed.emit('offline');
  assert.equal(feed.opens.at(-1), previous);
  assert.deepEqual(displayed, expected);
  close();
  assert.equal(feed.listenerCount('alert'), 0);
  assert.equal(feed.listenerCount('offline'), 0);
  assert.equal(feed.online, false);
  const opens = feed.opens.length;
  feed.dropWhile(randomUUID(), text);
  assert.equal(feed.opens.length, opens);
  assert.deepEqual(displayed, expected);
});
"""


def node_binary() -> str:
    node = shutil.which("node")
    if node:
        result = subprocess.run(
            [node, "-p", "process.versions.node.split('.')[0]"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        version = result.stdout.strip()
        if result.returncode == 0 and version.isdecimal() and int(version) >= 20:
            return node
    raise ValueError("This incident needs Node.js 20 or newer on PATH.")


def start(folder: Path) -> dict:
    node_binary()
    (folder / "alerts.mjs").write_text(CLIENT, encoding="utf-8")
    (folder / "feed.mjs").write_text(FEED, encoding="utf-8")
    (folder / "replay.test.mjs").write_text(REPLAY, encoding="utf-8")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    node = node_binary()
    with TemporaryDirectory(prefix="incident-m09-check-") as temp:
        work = Path(temp)
        (work / "feed.mjs").write_text(FEED, encoding="utf-8")
        (work / "verify.test.mjs").write_text(PROBE, encoding="utf-8")
        env = {**os.environ, "INCIDENT_M09_CLIENT": (folder / "alerts.mjs").resolve().as_uri()}
        result = subprocess.run(
            [node, "--test", "verify.test.mjs"],
            cwd=work,
            env=env,
            capture_output=True,
            check=False,
            timeout=20,
        )
    if result.returncode:
        raise ValueError(
            "Alerts did not resume once per event or the subscription stayed open after closing."
        )
