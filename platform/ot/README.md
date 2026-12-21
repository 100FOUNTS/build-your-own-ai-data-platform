# Module 19 platform files

`sparkplug_b.proto` is the [Eclipse Tahu v1.0.0 wire schema](https://github.com/eclipse-tahu/tahu/blob/v1.0.0/sparkplug_b/sparkplug_b.proto).
It and the generated Python bindings are available under the [Eclipse Public License 2.0](epl-v20.html).
The bindings were generated with `grpcio-tools==1.78.0` (Apache 2.0) using:

```sh
python -m grpc_tools.protoc -I platform/ot --python_out=platform/ot platform/ot/sparkplug_b.proto
```

Refresh the Docker requirements from the resolved OT group when changing dependencies:

```sh
uv export --locked --only-group ot --no-hashes --no-emit-project --no-header --no-annotate -o platform/ot/requirements.txt
```

The Docker runtime pins [asyncua](https://pypi.org/project/asyncua/2.2.0/) (LGPL-3.0-or-later),
[Paho](https://pypi.org/project/paho-mqtt/2.2.0/) (EPL-2.0 or BSD-3-Clause),
[protobuf](https://pypi.org/project/protobuf/6.33.6/) (BSD-3-Clause),
[cryptography](https://pypi.org/project/cryptography/50.0.2/) (Apache-2.0 or BSD-3-Clause),
[NumPy](https://pypi.org/project/numpy/2.5.4/) (BSD-3-Clause), and
[psycopg](https://pypi.org/project/psycopg/3.3.6/) (LGPL-3.0-or-later).
The Python, Mosquitto and TimescaleDB image references in Docker use multi-platform indexes with
Linux amd64 and arm64 manifests. [Mosquitto](https://hub.docker.com/_/eclipse-mosquitto) is EPL/EDL.
The `-oss` TimescaleDB image uses the [Apache 2 edition](https://www.tigerdata.com/docs/get-started/choose-your-path/timescaledb-editions).
