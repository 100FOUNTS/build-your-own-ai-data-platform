"""Module 19: exercise the live PLC, broker and historian in a private Compose project."""

import base64
import json
import random
import time
from datetime import UTC, datetime, timedelta

import pytest
from conftest import ROOT, ok, py, sh, tail, unique, wait_until

pytestmark = pytest.mark.slow
GROUP = "PLT01.Pumping.StationA"
NODE = "station-edge"
ANALOG = {
    "Vibration": ("vibration", "mm/s", 1),
    "BearingTemp": ("bearing_temp", "degC", 1),
    "DischargePressure": ("discharge_pressure", "kPa", 100),
    "MotorCurrent": ("motor_current", "A", 1),
    "Running": ("running", "bool", 1),
    "HighVibrationAlarm": ("high_vibration_alarm", "bool", 1),
}

WATCH = r"""
import json
import os
import paho.mqtt.client as mqtt
from sparkplug_b_pb2 import Payload

c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="acceptance-observer", clean_session=False)
c.username_pw_set("historian", os.environ["OT_READER_PASSWORD"])
c.on_connect = lambda c, u, f, r, p: c.subscribe("spBv1.0/PLT01.Pumping.StationA/+/station-edge", 1)
c.on_subscribe = lambda *_: print("SUBSCRIBED", flush=True)

def receive(_c, _u, msg):
    packet = Payload.FromString(msg.payload)
    metrics = {}
    for m in packet.metrics:
        field = m.WhichOneof("value")
        properties = {
            k: getattr(p, p.WhichOneof("value"))
            for k, p in zip(m.properties.keys, m.properties.values, strict=True)
        }
        metrics[m.name] = dict(value=getattr(m, field) if field else None, ts=m.timestamp,
                               historical=m.is_historical, datatype=m.datatype, properties=properties)
    print(json.dumps(dict(topic=msg.topic, seq=packet.seq if packet.HasField("seq") else None,
                          retained=msg.retain, qos=msg.qos, metrics=metrics, raw=msg.payload.hex())), flush=True)

c.on_message = receive
c.connect("ot-broker", 1883, 5)
c.loop_forever()
"""

UA_PROBE = r"""
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from asyncua import Client, ua
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
import pki

async def probe():
    url = "opc.tcp://ot-plc:4840/plc"
    certs = Path("/pki")
    clear = Client(url, timeout=3)
    clear.set_user("gateway")
    clear.set_password(os.environ["OT_UA_PASSWORD"])
    try:
        await clear.connect()
    except (ua.UaError, ConnectionError):
        pass
    else:
        await clear.disconnect()
        raise AssertionError("PLC accepted an unsecured session")

    with TemporaryDirectory() as d:
        cert, key = pki.write_pair(Path(d), "untrusted", pki.GATEWAY_URI)
        untrusted = Client(url, timeout=3)
        untrusted.application_uri = pki.GATEWAY_URI
        untrusted.set_user("gateway")
        untrusted.set_password(os.environ["OT_UA_PASSWORD"])
        await untrusted.set_security(SecurityPolicyBasic256Sha256, cert, key, server_certificate=certs / "plc.pem")
        try:
            await untrusted.connect()
        except (ua.UaError, ConnectionError):
            pass
        else:
            await untrusted.disconnect()
            raise AssertionError("PLC accepted an untrusted certificate")

    client = Client(url, timeout=3)
    client.application_uri = pki.GATEWAY_URI
    client.set_user("gateway")
    client.set_password(os.environ["OT_UA_PASSWORD"])
    await client.set_security(SecurityPolicyBasic256Sha256, certs / "cert.pem", certs / "key.pem",
                              server_certificate=certs / "plc.pem",
                              mode=ua.MessageSecurityMode.SignAndEncrypt)
    async with client:
        ns = await client.get_namespace_index("urn:plt01:station-a:plc")
        node = client.get_node(ua.NodeId("Pump_04.SpeedSetpoint", ns))
        before = await node.read_value()
        try:
            await node.write_value(before + 0.5)
        except ua.UaStatusCodeError as err:
            assert err.code in (ua.StatusCodes.BadUserAccessDenied, ua.StatusCodes.BadNotWritable), err
        else:
            raise AssertionError("gateway write to the simulated PLC succeeded")
        assert await node.read_value() == before

asyncio.run(probe())
"""

DUPLICATE = r"""
import os
import sys
from time import time_ns
from paho.mqtt import publish
from sparkplug_b_pb2 import Payload

topic, birth_wire, data_wire = sys.argv[1:]
birth_topic = topic.replace("/NDATA/", "/NBIRTH/")
death_topic = topic.replace("/NDATA/", "/NDEATH/")
birth = Payload.FromString(bytes.fromhex(birth_wire))
birth.timestamp = time_ns() // 1_000_000
session = next(metric for metric in birth.metrics if metric.name == "bdSeq")
session.long_value = (session.long_value + 1) % 256
death = Payload(timestamp=birth.timestamp)
death.metrics.add().CopyFrom(session)
duplicate = Payload.FromString(bytes.fromhex(data_wire))
duplicate.seq = 1
duplicate.timestamp = birth.timestamp
duplicate.metrics[0].is_historical = True
fence = Payload()
fence.CopyFrom(duplicate)
fence.seq = 2
fence.metrics[0].timestamp += 1
for key, prop in zip(fence.metrics[0].properties.keys, fence.metrics[0].properties.values, strict=True):
    if key == "source_tag":
        prop.string_value = "acceptance/fence"
fence.metrics[0].name = "quarantine/acceptance/fence"
fence.metrics[0].properties.keys.append("reason")
fence.metrics[0].properties.values.add(type=12, string_value="unknown_tag")
publish.multiple(
    [(birth_topic, birth.SerializeToString(), 1), (topic, duplicate.SerializeToString(), 1),
     (topic, fence.SerializeToString(), 1), (death_topic, death.SerializeToString(), 1)],
    client_id="station-edge", hostname="ot-broker",
    auth={"username": "edge", "password": os.environ["OT_EDGE_PASSWORD"]}
)
"""


class Lab:
    def __init__(self, project, folder):
        self.project = project
        self.observer = f"{project}-observer"
        self.runtime = f"plant-ot-runtime:{project}"
        self.map_file = folder / "mapping.json"
        self.map_file.write_text((ROOT / "services/ot/mapping.json").read_text(encoding="utf-8"))
        self.env = {
            "OT_RUNTIME_IMAGE": self.runtime,
            "OT_PKI_DIR": str(folder / "pki"),
            "OT_PLC_MANUAL": "1",
            "OT_PLC_SEED": "613",
            "OT_MAP_FILE": str(self.map_file),
            "OT_UA_PASSWORD": unique("ua"),
            "OT_EDGE_PASSWORD": unique("edge"),
            "OT_READER_PASSWORD": unique("reader"),
            "OT_DB_PASSWORD": unique("db"),
        }

    def cmd(self, *args, timeout=90, expect=True):
        result = sh(
            [
                "docker",
                "compose",
                "-p",
                self.project,
                "--profile",
                "ot",
                "-f",
                "compose.yaml",
                "-f",
                "deploy/ot/compose.yaml",
                *args,
            ],
            env=self.env,
            timeout=timeout,
        )
        if expect:
            ok(result.returncode == 0, f"OT lab command failed ({' '.join(args[:3])}).\n{tail(result)}")
        return result

    def docker(self, *args, timeout=30):
        result = sh(["docker", *args], timeout=timeout)
        ok(result.returncode == 0, f"The isolated OT probe could not run.\n{tail(result)}")
        return result.stdout.strip()

    def query(self, sql, *, wait=False):
        proc = self.cmd(
            "exec",
            "-T",
            "ot-db",
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "historian",
            "-d",
            "historian",
            "-c",
            sql,
            expect=not wait,
        )
        return proc.stdout.strip() if proc.returncode == 0 else None

    def panel(self, path, body=None):
        program = """
from urllib.request import Request, urlopen
import base64
import sys
path, body = sys.argv[1:]
request = Request('http://127.0.0.1:8480' + path, data=base64.b64decode(body) if body else None)
print(urlopen(request, timeout=5).read().decode())
"""
        payload = base64.b64encode(json.dumps(body).encode()).decode() if body is not None else ""
        return json.loads(self.cmd("exec", "-T", "ot-plc", "python", "-c", program, path, payload).stdout)

    def packets(self):
        return [
            json.loads(line)
            for line in self.docker("logs", self.observer).splitlines()
            if line.startswith("{")
        ]

    def until(self, description, fn, timeout=40):
        result = wait_until(fn, timeout=timeout, interval=0.35)
        if not result:
            logs = self.cmd("logs", "--tail", "8", "ot-gateway", "ot-historian", expect=False)
            ok(False, f"{description}\n{tail(logs, n=16)}")
        return result


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    for file in ("deploy/ot/compose.yaml", "services/ot/mapping.json"):
        ok(
            (ROOT / file).is_file(),
            f"Missing {file}. The OT lab needs a Compose overlay and a versioned map.",
        )
    ok(
        sh(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=15).returncode == 0,
        "Docker is required to exercise the OT, DMZ and IT networks.",
    )
    folder = tmp_path_factory.mktemp("m19")
    lab = Lab(unique("m19"), folder)
    result = py(["platform/ot/pki.py", "init", lab.env["OT_PKI_DIR"]])
    ok(result.returncode == 0, f"The lab application certificates could not be generated.\n{tail(result)}")
    try:
        lab.cmd("up", "-d", "--build", "--wait", "ot-plc", "ot-broker", "ot-db", timeout=320)
        lab.docker(
            "run",
            "-d",
            "--name",
            lab.observer,
            "--network",
            f"{lab.project}_ot-dmz",
            "-e",
            f"OT_READER_PASSWORD={lab.env['OT_READER_PASSWORD']}",
            lab.runtime,
            "python",
            "-u",
            "-c",
            WATCH,
        )
        lab.until(
            "The authenticated observer could not subscribe to the DMZ broker.",
            lambda: "SUBSCRIBED" in lab.docker("logs", lab.observer),
        )
        lab.cmd("up", "-d", "--build", "--wait", "ot-historian")
        lab.until(
            "The historian did not open its durable MQTT session.",
            lambda: "station-historian" in lab.cmd("logs", "ot-broker").stdout,
        )
        lab.cmd("up", "-d", "--build", "--wait", "ot-gateway")
        yield lab
    finally:
        sh(["docker", "rm", "-f", lab.observer], timeout=30)
        lab.cmd("down", "--volumes", "--remove-orphans", expect=False)
        sh(["docker", "image", "rm", lab.runtime], timeout=30)


def test_zones_and_read_only_identity(lab):
    topology = {
        "ot-plc": {"ot-floor"},
        "ot-gateway": {"ot-floor", "ot-dmz"},
        "ot-broker": {"ot-dmz"},
        "ot-historian": {"ot-dmz", "ot-it"},
        "ot-db": {"ot-it"},
    }
    for service, expected in topology.items():
        container = lab.cmd("ps", "-q", service).stdout.strip()
        inspect = json.loads(lab.docker("inspect", container))[0]
        networks = inspect["NetworkSettings"]["Networks"]
        host = inspect["HostConfig"]
        ok(
            set(networks) == {f"{lab.project}_{zone}" for zone in expected},
            f"{service} joins the wrong zones. A misplaced container bypasses the conduits.",
        )
        ok(
            not (host["Privileged"] or host["PortBindings"] or host["PublishAllPorts"]),
            f"{service} bypasses the lab boundaries with privileged networking or published ports.",
        )
        if service == "ot-plc":
            plc_ip = networks[f"{lab.project}_ot-floor"]["IPAddress"]
    lab.docker(
        "run",
        "--rm",
        "--network",
        f"{lab.project}_ot-it",
        lab.runtime,
        "python",
        "-c",
        """
import socket
import sys

with socket.create_connection(("ot-db", 5432), timeout=3):
    pass
try:
    socket.create_connection((sys.argv[1], 4840), timeout=2).close()
except OSError:
    pass
else:
    raise SystemExit("An IT-only client can connect directly to the PLC's actual address.")
""",
        plc_ip,
    )
    lab.docker(
        "run",
        "--rm",
        "--network",
        f"{lab.project}_ot-floor",
        "-v",
        f"{lab.env['OT_PKI_DIR']}/gateway:/pki:ro",
        "-e",
        f"OT_UA_PASSWORD={lab.env['OT_UA_PASSWORD']}",
        lab.runtime,
        "python",
        "-c",
        UA_PROBE,
    )
    for credentials, topic, why in (
        ([], f"spBv1.0/{GROUP}/NDATA/{NODE}", "anonymous connections must be refused"),
        (
            ["-u", "historian", "-P", lab.env["OT_READER_PASSWORD"]],
            f"spBv1.0/{GROUP}/NDATA/{NODE}",
            "the historian must not publish plant data",
        ),
        (
            ["-u", "edge", "-P", lab.env["OT_EDGE_PASSWORD"]],
            f"spBv1.0/{GROUP}/NCMD/{NODE}",
            "the gateway must not publish commands",
        ),
    ):
        result = lab.cmd(
            "exec",
            "-T",
            "ot-broker",
            "mosquitto_pub",
            "-V",
            "mqttv5",
            "-q",
            "1",
            *credentials,
            "-t",
            topic,
            "-m",
            "acl-probe",
            timeout=8,
            expect=False,
        )
        diagnostic = result.stdout + result.stderr
        ok("not authorized" in diagnostic.lower(), f"MQTT ACL violation or invalid probe: {why}.")


def records(lab, where="true"):
    raw = lab.query(
        "SELECT coalesce(json_agg(r), '[]') FROM ("
        "SELECT source_tag,source_ts,asset_id,metric,unit,map_version,quality,value "
        f"FROM readings WHERE {where}) r",
        wait=True,
    )
    return json.loads(raw) if raw is not None else []


def check_samples(expected, actual, version):
    by_key = {(r["source_tag"], datetime.fromisoformat(r["source_ts"])): r for r in actual}
    ok(len(by_key) == len(actual), "A source reading appears twice. Replay must preserve event identity.")
    for emitted in expected:
        tag = emitted["node"]
        row = by_key.get((tag, datetime.fromisoformat(emitted["ts"])))
        ok(row is not None, f"Missing {tag} at its original source time. An outage must not erase a scan.")
        group, name = tag.split("/")
        metric, unit, scale = ANALOG[name]
        ok(
            (row["asset_id"], row["metric"], row["unit"], row["map_version"])
            == (f"PLT01-P{100 + int(group[-2:])}", metric, unit, version),
            f"{tag} reached the wrong asset, metric, unit or mapping revision. Its value would be misleading.",
        )
        value = emitted["value"]
        ok(
            row["quality"] == emitted["quality"]
            and (row["value"] is None if value is None else row["value"] == pytest.approx(value * scale)),
            f"{tag} lost its value or full OPC UA status code. Raw history must preserve both.",
        )


def test_capture_replay_lifecycle_and_late_data(lab):
    mapping = json.loads(lab.map_file.read_text())
    version = mapping["version"]
    lab.until(
        "The historian did not ingest the initial 12-pump subscription snapshot.",
        lambda: len(records(lab)) == 72,
    )
    ok(
        lab.query("SELECT count(*) FROM timescaledb_information.hypertables WHERE hypertable_name='readings'")
        == "1",
        "readings must be a hypertable so PostgreSQL can prune source-time chunks.",
    )
    initial = lab.packets()
    birth = next((p for p in initial if "/NBIRTH/" in p["topic"]), None)
    ok(
        birth and birth["seq"] == 0 and birth["qos"] == 1 and not birth["retained"],
        "The first session needs a non-retained NBIRTH with seq=0.",
    )
    first_bd = birth["metrics"].get("bdSeq", {})
    ok(
        first_bd.get("datatype") == 8
        and isinstance(first_bd.get("value"), int)
        and 0 <= first_bd["value"] <= 255,
        "NBIRTH must advertise its session bdSeq.",
    )
    ok(
        set(birth["metrics"])
        == {"bdSeq"} | {f"{m['asset_id']}/{m['metric']}" for m in mapping["tags"].values()},
        "NBIRTH is missing the named metric catalog. A consumer must know the session's data model.",
    )
    check_samples(lab.panel("/journal"), records(lab), version)

    target = "Pump_09/DischargePressure"
    bucket = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=3)
    rng = random.Random(613)
    head, late, uncertain = [rng.uniform(2, 8) for _ in range(3)]

    def scan(offset, value, quality=0):
        return lab.panel(
            "/scan",
            {
                "ts": (bucket + timedelta(seconds=offset)).isoformat(),
                "overrides": {target: {"value": value, "quality": quality}},
            },
        )["tick"]

    def rollup():
        return (
            lab.query(
                "SELECT n_good || '|' || avg_value FROM readings_minute "
                f"WHERE asset_id='PLT01-P109' AND metric='discharge_pressure' AND bucket='{bucket.isoformat()}'",
                wait=True,
            )
            or ""
        )

    scan(42, head)
    lab.until(
        "The first pressure sample did not populate its source-time minute.",
        lambda: rollup().startswith("1|"),
    )

    def observer_sessions():
        return lab.docker("logs", lab.observer).splitlines().count("SUBSCRIBED")

    def historian_sessions():
        return sum(
            "New client connected" in line and "as station-historian " in line
            for line in lab.cmd("logs", "ot-broker").stdout.splitlines()
        )

    observer_before, historian_before = observer_sessions(), historian_sessions()
    lab.cmd("stop", "-t", "2", "ot-broker")
    outage_ticks = [scan(18, late, 0x00300000), scan(54, uncertain, 0x40930000), scan(57, 17, 0x808F0000)]
    for offset in (43, 44, 45, 46, 47, 48):
        outage_ticks.append(
            lab.panel("/scan", {"ts": (bucket + timedelta(seconds=offset)).isoformat()})["tick"]
        )
        time.sleep(0.15)
    # Allow the subscription's normal delivery interval before replacing the edge process.
    # The PLC remains still during replacement, so this measures saved data, not PLC history reads.
    time.sleep(1.5)
    lab.cmd("kill", "-s", "SIGKILL", "ot-gateway")
    lab.cmd("rm", "-f", "ot-gateway")
    lab.cmd("up", "-d", "--wait", "ot-broker")
    lab.until(
        "The test observer could not subscribe after the broker restarted.",
        lambda: observer_sessions() > observer_before,
    )
    lab.until(
        "The durable historian session did not reconnect after the broker restarted.",
        lambda: historian_sessions() > historian_before,
    )
    lab.cmd("up", "-d", "--wait", "ot-gateway")

    expected = lab.panel("/journal")
    lab.until(
        "Readings from the broker cut did not reach TimescaleDB, including scans older than the PLC cache.",
        lambda: len(records(lab)) >= len(expected),
        timeout=70,
    )
    all_rows = records(lab)
    check_samples(expected, all_rows, version)
    ok(len(all_rows) == len(expected), "Historian rows do not reconcile to the PLC journal after replay.")

    outage_count = sum(row["tick"] in outage_ticks for row in expected)

    def recovered_session():
        trace = lab.packets()
        births = [i for i, packet in enumerate(trace) if "/NBIRTH/" in packet["topic"]]
        if len(births) < 2:
            return None
        index = births[-1]
        replay = [packet for packet in trace[index + 1 :] if "/NDATA/" in packet["topic"]]
        return (trace[index], replay) if len(replay) >= outage_count else None

    rebirth, replay = lab.until(
        "The broker trace is missing the fresh birth or queued data after the cut.",
        recovered_session,
    )
    replay_bd = rebirth["metrics"]["bdSeq"]["value"]
    ok(
        rebirth["seq"] == 0 and replay_bd != first_bd["value"],
        "A reconnect needs a new birth and distinct bdSeq before replay.",
    )
    unique_data = list({(p["seq"], p["raw"]): p for p in replay}.values())
    ok(
        len(unique_data) > 256 and all(p["seq"] == i % 256 for i, p in enumerate(unique_data, 1)),
        "Data packets must follow the birth sequence and wrap from 255 to 0 within a session.",
    )
    metrics = {
        (m["properties"]["source_tag"], m["ts"]): m for p in unique_data for m in p["metrics"].values()
    }
    for row in expected:
        if row["tick"] not in outage_ticks:
            continue
        key = (row["node"], round(datetime.fromisoformat(row["ts"]).timestamp() * 1000))
        metric = metrics.get(key)
        ok(
            metric and metric["historical"] and metric["properties"]["quality"] == row["quality"],
            "A replayed metric must carry the PLC's original source timestamp, quality and historical flag.",
        )

    good = [
        r["value"] * 100
        for r in expected
        if r["node"] == target
        and (r["quality"] & 0xC0000000) == 0
        and bucket <= datetime.fromisoformat(r["ts"]) < bucket + timedelta(minutes=1)
    ]
    lab.until(
        "The late Good pressure sample never updated its earlier bucket.",
        lambda: rollup().startswith(f"{len(good)}|"),
    )
    ok(
        float(rollup().split("|")[1]) == pytest.approx(sum(good) / len(good)),
        "The pressure minute must exclude Uncertain and Bad samples but include late Good samples.",
    )

    tag = lab.panel("/add_tag", {"group": "Pump_06", "tag": "SealFlush", "unit": "bar", "value": 3.625})[
        "tag"
    ]
    lab.until(
        "An unmapped tag disappeared. Quarantine the original source tag, reading, unit and quality.",
        lambda: (
            lab.query(
                f"SELECT count(*) FROM quarantine WHERE source_tag='{tag}' AND reason='unknown_tag'"
                " AND unit='bar' AND quality=0 AND value=3.625",
                wait=True,
            )
            == "1"
        ),
    )
    ok(not records(lab, f"source_tag='{tag}'"), "Unknown tags must never become trusted historian readings.")

    lab.cmd("kill", "-s", "SIGKILL", "ot-gateway")
    lab.until(
        "The broker did not emit a matching Last Will or the historian kept the dead gateway online.",
        lambda: (
            any(
                "/NDEATH/" in p["topic"]
                and p["qos"] == 1
                and not p["retained"]
                and p["metrics"].get("bdSeq", {}).get("value") == replay_bd
                for p in lab.packets()
            )
            and lab.query(
                f"SELECT online::text FROM gateway_state WHERE node='{NODE}' AND bd_seq={replay_bd}"
            )
            == "false"
        ),
    )

    duplicate = next(
        p for p in unique_data if any(m["properties"]["source_tag"] == target for m in p["metrics"].values())
    )
    lab.docker(
        "exec",
        "-e",
        f"OT_EDGE_PASSWORD={lab.env['OT_EDGE_PASSWORD']}",
        lab.observer,
        "python",
        "-c",
        DUPLICATE,
        duplicate["topic"],
        rebirth["raw"],
        duplicate["raw"],
    )
    lab.until(
        "The historian did not acknowledge traffic after the deliberately redelivered reading.",
        lambda: (
            lab.query("SELECT count(*) FROM quarantine WHERE source_tag='acceptance/fence'") == "1"
            and lab.query(f"SELECT online::text FROM gateway_state WHERE node='{NODE}'") == "false"
        ),
    )
    ok(len(records(lab)) == len(all_rows), "A redelivered MQTT packet created a duplicate raw row.")
    ok(rollup().startswith(f"{len(good)}|"), "A redelivered MQTT packet changed the minute aggregate.")

    revised = mapping["tags"][target]
    revised.update(asset_id="PLT01-P101", metric="remanifold_pressure", scale=82.5, offset=11)
    mapping["version"] = unique("plant_v2")
    lab.map_file.write_text(json.dumps(mapping), encoding="utf-8")
    lab.cmd("up", "-d", "--force-recreate", "--wait", "ot-gateway")
    lab.until(
        "The gateway did not announce itself online after loading the second mapping.",
        lambda: lab.query(f"SELECT online::text FROM gateway_state WHERE node='{NODE}'") == "true",
    )
    latest = datetime.now(UTC).replace(microsecond=0)
    lab.panel("/scan", {"ts": latest.isoformat(), "overrides": {target: {"value": 6.29}}})
    new_rows = lab.until(
        "A file-only mapping change did not reach the historian.",
        lambda: records(lab, f"source_tag='{target}' AND source_ts='{latest.isoformat()}'"),
    )
    new = new_rows[0]
    ok(
        (new["asset_id"], new["metric"], new["map_version"], new["unit"], new["value"])
        == ("PLT01-P101", "remanifold_pressure", mapping["version"], "kPa", pytest.approx(6.29 * 82.5 + 11)),
        "After a change window, mapping identity, linear conversion and version must come from the new file.",
    )

    old_bucket = bucket - timedelta(days=35)
    lab.panel("/scan", {"ts": old_bucket.isoformat(), "overrides": {target: {"value": 4.49}}})
    old_summary = (
        "SELECT n_good FROM readings_minute WHERE asset_id='PLT01-P101' "
        f"AND metric='remanifold_pressure' AND bucket='{old_bucket.isoformat()}'"
    )
    lab.until(
        "A historical pressure sample did not create a stored minute before raw retention.",
        lambda: lab.query(old_summary) == "1",
    )
    lab.until(
        "A 35-day-old chunk remained after the scheduled 30-day raw retention sweep.",
        lambda: (
            lab.query(f"SELECT count(*) FROM readings WHERE source_ts='{old_bucket.isoformat()}'", wait=True)
            == "0"
        ),
        timeout=38,
    )
    ok(
        lab.query(old_summary) == "1" and rollup().startswith(f"{len(good)}|"),
        "Dropping raw chunks must leave historical summaries in place.",
    )
