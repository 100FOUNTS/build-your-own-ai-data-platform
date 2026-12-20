"""Spoilers: this module builds and verifies the incident, including its cause."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from confluent_kafka import Consumer, KafkaError, KafkaException, Producer, TopicCollection, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic

SYMPTOM = (
    "Operations: the reading export comes back short after restarts. Last night's count is in restart.log."
)
WHERE = "Sandbox: .incidents/m02. Run uv run python .incidents/m02/reproduce.py on a fresh sandbox."
SERVICES = ("redpanda",)

WORKER = """import argparse
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path

from confluent_kafka import OFFSET_STORED, Consumer, KafkaError, KafkaException, TopicPartition

from output import Export


def dispatch(consumer, export, batch):
    consumer.commit(message=batch[-1], asynchronous=False)
    for message in batch:
        reading = json.loads(message.value())
        export.save(reading)


def run(config, export):
    with closing(Consumer({
        "bootstrap.servers": config["bootstrap"],
        "group.id": config["group"],
        "enable.auto.commit": False,
        "enable.partition.eof": True,
        "auto.offset.reset": "earliest",
        "allow.auto.create.topics": False,
        "socket.timeout.ms": 3000,
    })) as consumer:
        consumer.assign([TopicPartition(config["topic"], 0, OFFSET_STORED)])
        batch = []
        while True:
            message = consumer.poll(5)
            if message is None:
                raise TimeoutError("No broker response before the export deadline")
            if message.error():
                if message.error().code() != KafkaError._PARTITION_EOF:
                    raise KafkaException(message.error())
                if batch:
                    dispatch(consumer, export, batch)
                break
            batch.append(message)
            if len(batch) == 3:
                dispatch(consumer, export, batch)
                batch.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--stop-at")
    parser.add_argument("--stage", choices=("before", "after"))
    args = parser.parse_args()
    try:
        with closing(Export(args.database, args.stop_at, args.stage)) as export:
            run(json.loads(args.config.read_text(encoding="utf-8")), export)
    except OSError as exc:
        print(f"{datetime.now().isoformat(timespec='seconds')} export interrupted: {exc}")
        raise SystemExit(1) from exc
"""

OUTPUT = """import json
import sqlite3


class Export:
    def __init__(self, database, stop_at=None, stage=None):
        self.db = sqlite3.connect(database)
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS readings (reading_id TEXT, payload TEXT)")
        self.stop_at = stop_at
        self.stage = stage

    def close(self):
        self.db.close()

    def save(self, reading):
        reading_id = reading["reading_id"]
        if reading_id == self.stop_at and self.stage == "before":
            raise OSError("output volume temporarily unavailable")
        with self.db:
            self.db.execute("INSERT INTO readings VALUES (?, ?)", (reading_id, json.dumps(reading)))
        if reading_id == self.stop_at and self.stage == "after":
            raise OSError("output volume temporarily unavailable")
"""

REPRODUCE = """import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

folder = Path(__file__).resolve().parent
database = folder / "export.sqlite"
if database.exists():
    raise SystemExit("Run make incident-reset N=2 before reproducing again.")

def launch(*options):
    return subprocess.run(
        [sys.executable, folder / "worker.py", folder / "connection.json", database, *options],
        check=False, timeout=12,
    ).returncode

def count():
    with closing(sqlite3.connect(database)) as conn:
        return conn.execute("SELECT count(*) FROM readings").fetchone()[0]

stopped = launch("--stop-at", "MT-008", "--stage", "before")
print(f"At interruption: {count()} exported, exit {stopped}.", flush=True)
resumed = launch()
print(f"After restart: {count()} exported of 12 sent, exit {resumed}.")
"""


def bootstrap():
    return os.environ.get("INCIDENT_KAFKA_BOOTSTRAP") or os.environ.get("KAFKA_BOOTSTRAP", "localhost:19092")


def admin_client(address):
    return AdminClient({"bootstrap.servers": address, "socket.timeout.ms": 3000})


def require_broker(client):
    try:
        client.list_topics(timeout=3)
    except KafkaException as exc:
        raise ConnectionError(
            "Cannot reach Redpanda. Run make up-stream or set INCIDENT_KAFKA_BOOTSTRAP."
        ) from exc


def topic_id(client, name):
    try:
        description = client.describe_topics(TopicCollection([name]), request_timeout=4)[name].result(5)
    except KafkaException as exc:
        if exc.args[0].code() == KafkaError.UNKNOWN_TOPIC_OR_PART:
            return None
        raise
    return str(description.topic_id)


def delete_topic(client, name):
    try:
        client.delete_topics([name], operation_timeout=4, request_timeout=5)[name].result(6)
    except KafkaException as exc:
        if exc.args[0].code() != KafkaError.UNKNOWN_TOPIC_OR_PART:
            raise


def delete_group(client, name):
    try:
        client.delete_consumer_groups([name], request_timeout=4)[name].result(5)
    except KafkaException as exc:
        if exc.args[0].code() != KafkaError.GROUP_ID_NOT_FOUND:
            raise


@contextmanager
def broker_errors():
    try:
        yield
    except (KafkaException, TimeoutError) as exc:
        raise ValueError(f"The incident could not complete a broker operation: {exc}") from exc


def new_connection(address):
    token = uuid4().hex
    return {
        "token": token,
        "bootstrap": address,
        "topic": f"incident-m02-{token}",
        "group": f"incident-m02-{token}-export",
    }


def create_topic(client, config):
    name = config["topic"]
    client.create_topics(
        [NewTopic(name, num_partitions=1, replication_factor=1)], operation_timeout=4, request_timeout=5
    )[name].result(6)
    try:
        identity = topic_id(client, name)
        if identity is None:
            raise ValueError("The incident topic did not appear after creation.")
        config["topic_id"] = identity
    except BaseException:
        delete_topic(client, name)
        raise


@broker_errors()
def reset(state: dict) -> None:
    if not state:
        return
    token = state["token"]
    if (
        UUID(hex=token).hex != token
        or state["topic"] != f"incident-m02-{token}"
        or state["group"] != f"incident-m02-{token}-export"
    ):
        raise ValueError("The broker names do not match this incident.")
    client = admin_client(state["bootstrap"])
    identity = topic_id(client, state["topic"])
    if identity is not None and identity != state["topic_id"]:
        raise ValueError("The topic belongs to a different incident. No broker resources were removed.")
    delete_group(client, state["group"])
    if identity is not None:
        delete_topic(client, state["topic"])


def send(config, readings):
    producer = Producer({"bootstrap.servers": config["bootstrap"], "message.timeout.ms": 4000})
    errors = []

    def delivered(error, message):
        if error is not None:
            errors.append(error)

    for reading in readings:
        producer.produce(
            config["topic"],
            partition=0,
            key=reading["reading_id"],
            value=json.dumps(reading),
            on_delivery=delivered,
        )
    if producer.flush(5) or errors:
        raise ValueError("Could not deliver the readings to the incident topic.")


def reading(identifier, value):
    return {"reading_id": identifier, "asset_id": "P147", "vibration": value}


@broker_errors()
def start(folder: Path) -> dict:
    config = new_connection(bootstrap())
    client = admin_client(config["bootstrap"])
    require_broker(client)
    create_topic(client, config)
    try:
        (folder / "worker.py").write_text(WORKER, encoding="utf-8")
        (folder / "output.py").write_text(OUTPUT, encoding="utf-8")
        (folder / "reproduce.py").write_text(REPRODUCE, encoding="utf-8")
        (folder / "connection.json").write_text(json.dumps(config), encoding="utf-8")
        (folder / "restart.log").write_text(
            "02:10 gateway: 12 readings published\n"
            "02:11 export: 7 rows at interruption\n"
            "02:14 export: worker back, 10 rows in the destination\n",
            encoding="utf-8",
        )
        send(config, [reading(f"MT-{index:03}", round(2 + index / 10, 1)) for index in range(1, 13)])
    except BaseException:
        reset(config)
        raise
    return config


def launch(work, *, stop_at=None, stage=None):
    options = [] if stop_at is None else ["--stop-at", stop_at, "--stage", stage]
    return subprocess.run(
        [sys.executable, work / "worker.py", work / "connection.json", work / "export.sqlite", *options],
        cwd=work,
        capture_output=True,
        text=True,
        timeout=9,
        check=False,
    ).returncode


def exported(work):
    path = work / "export.sqlite"
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path)) as db:
            return [json.loads(payload) for (payload,) in db.execute("SELECT payload FROM readings")]
    except (sqlite3.Error, ValueError) as exc:
        raise ValueError("The restart check could not read the export.") from exc


def offset(config):
    with closing(
        Consumer(
            {
                "bootstrap.servers": config["bootstrap"],
                "group.id": config["group"],
                "enable.auto.commit": False,
                "socket.timeout.ms": 3000,
            }
        )
    ) as consumer:
        position = consumer.committed([TopicPartition(config["topic"], 0)], timeout=3)[0]
    if position.error is not None:
        raise KafkaException(position.error)
    return position.offset


def verify(work, config):
    rows = [reading(f"VT-{n}", n / 10) for n in (146, 274, 375, 889, 964)]
    first, second, third, fourth, last = rows
    send(config, rows[:-1])
    if launch(work, stop_at=second["reading_id"], stage="before") == 0:
        raise ValueError("The export interruption before a write must be visible as an unsuccessful run.")
    if offset(config) > 1:
        raise ValueError("After the first interruption, the group has advanced past a missing export row.")
    if launch(work, stop_at=third["reading_id"], stage="after") == 0:
        raise ValueError("The export interruption after a write must be visible as an unsuccessful run.")
    if third not in exported(work):
        raise ValueError("The replay did not reach the second interruption at the export.")
    if launch(work) != 0:
        raise ValueError("The worker did not finish after the volume came back.")
    send(config, [fourth, last, first])
    if launch(work) != 0:
        raise ValueError("The worker did not finish after more readings arrived.")
    actual = Counter(tuple(sorted(row.items())) for row in exported(work))
    expected = Counter(tuple(sorted(row.items())) for row in rows)
    if actual != expected:
        raise ValueError(
            "The export must contain each original reading once after the restart and redelivery."
        )
    if offset(config) != 7:
        raise ValueError("The group did not record its progress through the completed export.")


@broker_errors()
def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    config = new_connection(state["bootstrap"])
    client = admin_client(config["bootstrap"])
    require_broker(client)
    create_topic(client, config)
    try:
        with TemporaryDirectory(prefix="incident-m02-") as temp:
            work = Path(temp)
            shutil.copyfile(folder / "worker.py", work / "worker.py")
            (work / "output.py").write_text(OUTPUT, encoding="utf-8")
            (work / "connection.json").write_text(json.dumps(config), encoding="utf-8")
            verify(work, config)
    finally:
        reset(config)
