"""Spoilers: this module builds and verifies the incident, including its cause."""

import json
import select
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import yaml

CONTEXT = "kind-plant"
IMAGE = "python:3.12-slim"
APP = "dispatch"
SYMPTOM = "Dispatch: the morning rollout has stalled. Some people get an error opening the same work order."
WHERE = "Sandbox: .incidents/m12. Read handoff.log and inspect the namespace named in namespace.txt."
SERVICES = ("kind cluster plant",)
HANDOFF = """07:03  Release started, with two replicas requested.
07:06  Order 4811 opened for the first worker. Retry from the desk returned 503.
07:07  Events for the new replica included HTTP 503 from a health check.
07:09  The same replica started again. Rollout still waiting for available replicas.
07:12  One shift export ended before the response was complete, during pod termination.

Service contract: /orders/<id> serves orders when the catalog is loaded.
/exports/<id> streams a response and may need several seconds to finish.
The release needs two available replicas. Keep readiness and liveness checks,
and keep resource requests and limits on the dispatch container.
"""
SERVER = '''import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ready = threading.Event()
draining = threading.Event()


def open_catalog():
    time.sleep(3)
    catalog = bytearray(b"x") * (int(os.environ.get("CATALOG_MIB", "32")) * 1024**2)
    time.sleep(int(os.environ.get("OPEN_SECONDS", "8")) - 3)
    print(f"catalog: {len(catalog)} bytes loaded", flush=True)
    ready.set()
    draining.wait()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        serving = ready.is_set() and not draining.is_set()
        if self.path == "/live":
            status, body = 200, "live"
        elif self.path == "/ready":
            status, body = (200, "ready") if serving else (503, "not ready")
        elif not serving:
            status, body = 503, "catalog unavailable"
        elif self.path.startswith("/orders/"):
            status, body = 200, self.path
        elif self.path.startswith("/exports/"):
            status, body = 200, self.path
        else:
            status, body = 404, "not found"
        data = (body + "\\n").encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.flush()
        if status == 200 and self.path.startswith("/exports/"):
            time.sleep(int(os.environ.get("EXPORT_SECONDS", "5")))
        self.wfile.write(data)


class Server(ThreadingHTTPServer):
    daemon_threads = False


with Server(("0.0.0.0", 8080), Handler) as server:
    def stop(signum, frame):
        if not draining.is_set():
            print("dispatch: shutting down", flush=True)
            draining.set()
            threading.Thread(target=server.shutdown).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    threading.Thread(target=open_catalog, daemon=True).start()
    print("dispatch: listening on 8080", flush=True)
    server.serve_forever(poll_interval=0.1)
'''
CLIENT = """import sys
import urllib.request

with urllib.request.urlopen(sys.argv[1], timeout=10) as response:
    print(response.status, flush=True)
    print(response.read().decode().strip(), flush=True)
"""


def command(*args: str, namespace: str | None = None) -> list[str]:
    base = ["kubectl", "--context", CONTEXT, "--request-timeout=7s"]
    if namespace:
        base.extend(["-n", namespace])
    return [*base, *args]


def remaining(deadline: float, maximum: float = 7) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise ValueError("Timed out waiting for the dispatch rollout or an in-flight export.")
    return min(left, maximum)


def kube(*args: str, namespace=None, data=None, deadline=None, check=True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        command(*args, namespace=namespace),
        input=json.dumps(data) if data is not None else None,
        text=True,
        capture_output=True,
        timeout=remaining(deadline) if deadline is not None else 7,
        check=False,
    )
    if check and result.returncode:
        raise ValueError("Kubernetes request failed.\n" + result.stderr.strip())
    return result


def deployment() -> dict:
    readiness = {"httpGet": {"path": "/live", "port": 8080}, "periodSeconds": 1}
    liveness = {
        "httpGet": {"path": "/ready", "port": 8080},
        "initialDelaySeconds": 1,
        "periodSeconds": 2,
        "failureThreshold": 4,
    }
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": APP},
        "spec": {
            "replicas": 2,
            "selector": {"matchLabels": {"app": APP}},
            "minReadySeconds": 8,
            "progressDeadlineSeconds": 30,
            "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}},
            "template": {
                "metadata": {"labels": {"app": APP}},
                "spec": {
                    "terminationGracePeriodSeconds": 1,
                    "containers": [
                        {
                            "name": APP,
                            "image": IMAGE,
                            "command": ["python", "-u", "/app/server.py"],
                            "ports": [{"containerPort": 8080}],
                            "resources": {"requests": {"cpu": "30m", "memory": "20Mi"},
                                          "limits": {"cpu": "250m", "memory": "28Mi"}},
                            "readinessProbe": readiness,
                            "livenessProbe": liveness,
                            "volumeMounts": [{"name": "dispatch", "mountPath": "/app", "readOnly": True}],
                        }
                    ],
                    "volumes": [{"name": "dispatch", "configMap": {"name": APP}}],
                },
            },
        },
    }


def apply(namespace: str, *resources: dict, deadline=None) -> None:
    kube("apply", "-f", "-", namespace=namespace, deadline=deadline,
         data={"apiVersion": "v1", "kind": "List", "items": list(resources)})


def start(folder: Path) -> dict:
    token = uuid4().hex
    namespace = f"incident-m12-{token[:12]}"
    spec = deployment()
    (folder / "deployment.yaml").write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    (folder / "server.py").write_text(SERVER, encoding="utf-8")
    (folder / "handoff.log").write_text(HANDOFF, encoding="utf-8")
    (folder / "namespace.txt").write_text(namespace + "\n", encoding="utf-8")

    created = kube(
        "create", "-f", "-", "-o", "json",
        data={"apiVersion": "v1", "kind": "Namespace",
              "metadata": {"name": namespace, "labels": {"incident-owner": token}}},
    )
    state = {"namespace": namespace, "token": token, "uid": json.loads(created.stdout)["metadata"]["uid"]}
    config = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": APP}, "data": {"server.py": SERVER}}
    service = {
        "apiVersion": "v1", "kind": "Service", "metadata": {"name": APP},
        "spec": {"selector": {"app": APP}, "ports": [{"port": 8080}]},
    }
    try:
        apply(namespace, config, service, spec)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        reset(state)
        raise
    return state


def owned_namespace(state: dict, *, missing_ok=False, deadline=None) -> str | None:
    name = state["namespace"]
    if not name.startswith("incident-m12-"):
        raise ValueError("The namespace does not belong to this incident.")
    result = kube("get", "namespace", name, "--ignore-not-found", "-o", "json", deadline=deadline)
    if missing_ok and not result.stdout.strip():
        return None
    metadata = (json.loads(result.stdout) if result.stdout.strip() else {}).get("metadata", {})
    if metadata.get("uid") != state["uid"] or metadata.get("labels", {}).get("incident-owner") != state["token"]:
        raise ValueError("The namespace is missing or belongs to another incident. No changes applied.")
    return name


def reset(state: dict) -> None:
    if namespace := owned_namespace(state, missing_ok=True):
        kube("delete", "namespace", namespace, "--wait=false")


def candidate(folder: Path) -> dict:
    try:
        spec = yaml.safe_load((folder / "deployment.yaml").read_text(encoding="utf-8"))
        pod = spec["spec"]["template"]["spec"]
        containers = pod["containers"]
        container = next(item for item in containers if item["name"] == APP)
    except (yaml.YAMLError, KeyError, TypeError, StopIteration) as exc:
        raise ValueError("Save a valid dispatch Deployment in deployment.yaml.") from exc

    original = deployment()
    if (
        spec["apiVersion"] != "apps/v1"
        or spec["kind"] != "Deployment"
        or spec["metadata"].get("name") != APP
        or spec["spec"].get("replicas") != 2
        or spec["spec"]["selector"] != original["spec"]["selector"]
        or spec["spec"]["template"]["metadata"]["labels"].get("app") != APP
        or container.get("image") != IMAGE
        or container.get("command") != ["python", "-u", "/app/server.py"]
    ):
        raise ValueError("Keep the dispatch Deployment, its two replicas, and the inherited app and image.")
    if any(not container.get(probe) for probe in ("readinessProbe", "livenessProbe")):
        raise ValueError("Keep both readiness and liveness probes on the dispatch container.")
    for field in ("requests", "limits"):
        amounts = container.get("resources", {}).get(field, {})
        if not all(amounts.get(resource) for resource in ("cpu", "memory")):
            raise ValueError("Keep CPU and memory requests and limits on the dispatch container.")
    # The namespace and test settings come from the runner, not the submitted manifest.
    spec["metadata"] = {"name": APP}
    spec["spec"]["template"]["metadata"]["labels"]["incident-run"] = uuid4().hex
    inputs = {"CATALOG_MIB": "36", "OPEN_SECONDS": "9", "EXPORT_SECONDS": "6"}
    container["env"] = [
        item for item in container.get("env", []) if item["name"] not in inputs
    ] + [{"name": name, "value": value} for name, value in inputs.items()]
    return spec


def http_args(from_pod: str, host: str, path: str) -> list[str]:
    return ["exec", from_pod, "-c", APP, "--", "python", "-u", "-c", CLIENT, f"http://{host}:8080{path}"]


def pods_ready(namespace: str, selector: str, deadline: float, path: str) -> list[dict]:
    # Kubernetes probes and the API owner disagree during the inherited startup. Check an order
    # as soon as a new pod reports Ready, and keep watching until both replicas are Available.
    checked = set()
    while True:
        result = kube("get", "pods", "-l", selector, "-o", "json", namespace=namespace, deadline=deadline)
        active = [pod for pod in json.loads(result.stdout)["items"] if not pod["metadata"].get("deletionTimestamp")]
        ready = []
        for pod in active:
            name = pod["metadata"]["name"]
            if any(s["restartCount"] for s in pod.get("status", {}).get("containerStatuses", [])):
                raise ValueError("A new dispatch container restarted. Check its events and previous logs.")
            if any(c["type"] == "Ready" and c["status"] == "True" for c in pod.get("status", {}).get("conditions", [])):
                if name not in checked:
                    response = kube(*http_args(name, "localhost", path),
                                    namespace=namespace, deadline=deadline, check=False)
                    if response.returncode or response.stdout.splitlines() != ["200", path]:
                        raise ValueError("A Ready replica could not serve an order. Check when it receives traffic.")
                    checked.add(name)
                ready.append(pod)
        rollout = kube("get", "deployment", APP, "-o", "json", namespace=namespace, deadline=deadline)
        view = json.loads(rollout.stdout)
        status = view["status"]
        if (len(ready) == 2 and status.get("observedGeneration") == view["metadata"]["generation"]
                and status.get("availableReplicas") == status.get("updatedReplicas") == status.get("replicas") == 2):
            return ready
        time.sleep(0.4)


def verify_drain(namespace: str, pods: list[dict], deadline: float, path: str) -> None:
    target, client = pods
    # The second replica opens an export to the original pod. Wait for response headers
    # before deleting the target so the request is already in flight at termination.
    ip = target["status"]["podIP"]
    host = f"[{ip}]" if ":" in ip else ip
    with subprocess.Popen(
        command(*http_args(client["metadata"]["name"], host, path), namespace=namespace),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as request:
        try:
            if not select.select([request.stdout], [], [], remaining(deadline))[0]:
                raise ValueError("The export did not start on the target replica.")
            if request.stdout.readline().strip() != "200":
                raise ValueError("The export did not return HTTP 200 before termination.")
            kube("delete", "pod", target["metadata"]["name"], "--wait=false",
                 namespace=namespace, deadline=deadline)
            body, _ = request.communicate(timeout=remaining(deadline, 10))
            if request.returncode or body.strip() != path:
                raise ValueError("Terminating a replica cut an in-flight export short.")
        finally:
            if request.poll() is None:
                request.kill()


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    deadline = time.monotonic() + 56
    spec = candidate(folder)
    namespace = owned_namespace(state, deadline=deadline)
    apply(namespace, spec, deadline=deadline)
    labels = spec["spec"]["template"]["metadata"]["labels"]
    selector = f'app={APP},incident-run={labels["incident-run"]}'
    order = f"/orders/{uuid4().int % 10**8}"
    pods = pods_ready(namespace, selector, deadline, order)
    response = kube(*http_args(pods[0]["metadata"]["name"], APP, order), namespace=namespace, deadline=deadline)
    if response.stdout.splitlines() != ["200", order]:
        raise ValueError("The dispatch Service could not serve the order.")
    verify_drain(namespace, pods, deadline, f"/exports/{uuid4().hex[:10]}")
