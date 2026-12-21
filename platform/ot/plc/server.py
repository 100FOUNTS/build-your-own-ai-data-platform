"""PLT01's simulated PLC. The loopback panel is for the lab operator."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pki
from asyncua import Server, ua
from asyncua.common.utils import ServiceError
from asyncua.crypto.permission_rules import SimpleRoleRuleset, User, UserRole
from asyncua.server.user_managers import UserManager
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from physics import ASSET_IDS, signals

NS = "urn:plt01:station-a:plc"
ANALOG = {
    "Vibration": ("VIB_MM_S", "mm/s", 1.0),
    "BearingTemp": ("TEMP_BEARING", "degC", 1.0),
    "DischargePressure": ("PRESS_DISCH", "bar", 0.01),
    "MotorCurrent": ("CURRENT_A", "A", 1.0),
}
UNIT_CODE = {"mm/s": "C16", "degC": "CEL", "bar": "BAR", "A": "AMP", "%": "P1"}


class Users(UserManager):
    def get_user(self, iserver, username=None, password=None, certificate=None):
        if username == "gateway" and password == os.environ["OT_UA_PASSWORD"]:
            return User(role=UserRole.User, name=username)
        return None


class ReadOnly(SimpleRoleRuleset):
    def check_validity(self, user, action_type_id, body):
        if user.role == UserRole.User and action_type_id == ua.NodeId(
            ua.ObjectIds.WriteRequest_Encoding_DefaultBinary
        ):
            return False
        return super().check_validity(user, action_type_id, body)


async def validate_client(cert, application):
    now = datetime.now(UTC)
    if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
        raise ServiceError(ua.StatusCodes.BadCertificateTimeInvalid)
    try:
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        if application.ApplicationUri not in names.get_values_for_type(x509.UniformResourceIdentifier):
            raise ServiceError(ua.StatusCodes.BadCertificateUriInvalid)
    except x509.ExtensionNotFound:
        raise ServiceError(ua.StatusCodes.BadCertificateUriInvalid) from None
    der = cert.public_bytes(serialization.Encoding.DER)
    for trusted in Path("/pki/trusted").glob("*.pem"):
        allowed = x509.load_pem_x509_certificate(trusted.read_bytes())
        if allowed.public_bytes(serialization.Encoding.DER) == der:
            return
    raise ServiceError(ua.StatusCodes.BadCertificateUntrusted)


class Plc:
    def __init__(self):
        self.server = Server(user_manager=Users())
        self.manual = os.environ.get("OT_PLC_MANUAL") == "1"
        self.tick = 0
        self.last_scan = datetime.min.replace(tzinfo=UTC)
        self.nodes = {}
        self.types = {}
        self.groups = {}
        self.extra = {}
        self.last = {}
        self.journal = []
        self.lock = asyncio.Lock()
        self.seed = int(os.environ.get("OT_PLC_SEED", "19"))

    async def setup(self):
        await self.server.init()
        await self.server.set_application_uri(pki.SERVER_URI)
        self.server.set_endpoint("opc.tcp://0.0.0.0:4840/plc")
        self.server.set_server_name("PLT01 station A PLC")
        self.server.set_identity_tokens([ua.UserNameIdentityToken])
        self.server.set_security_policy(
            [ua.SecurityPolicyType.Basic256Sha256_SignAndEncrypt], permission_ruleset=ReadOnly()
        )
        await self.server.load_certificate("/pki/server/cert.pem")
        await self.server.load_private_key("/pki/server/key.pem")
        self.server.set_certificate_validator(validate_client)
        self.ns = await self.server.register_namespace(NS)
        root = await self.server.nodes.objects.add_object(
            ua.NodeId("PumpStation", self.ns), ua.QualifiedName("PumpStation", self.ns)
        )
        for index in range(len(ASSET_IDS)):
            group = f"Pump_{index + 1:02d}"
            self.groups[group] = await root.add_object(
                ua.NodeId(group, self.ns), ua.QualifiedName(group, self.ns)
            )
            for tag, (_, unit, _) in ANALOG.items():
                await self.add_tag(group, tag, 0.0, ua.VariantType.Double, unit)
            await self.add_tag(group, "Running", True, ua.VariantType.Boolean)
            await self.add_tag(group, "HighVibrationAlarm", False, ua.VariantType.Boolean)
            await self.add_tag(group, "SpeedSetpoint", 75.0, ua.VariantType.Double, "%")
            await self.nodes[f"{group}/SpeedSetpoint"].set_writable()
        await self.scan()

    async def add_tag(self, group, tag, value, variant, unit=None):
        name = f"{group}/{tag}"
        node = await self.groups[group].add_variable(
            ua.NodeId(name.replace("/", "."), self.ns), ua.QualifiedName(tag, self.ns), value, variant
        )
        if unit:
            eu = ua.EUInformation(
                NamespaceUri="http://www.opcfoundation.org/UA/units/un/cefact",
                UnitId=int.from_bytes(UNIT_CODE[unit].encode(), "big"),
                DisplayName=ua.LocalizedText(unit),
                Description=ua.LocalizedText(unit),
            )
            await node.add_property(
                ua.NodeId(f"{node.nodeid.Identifier}.EngineeringUnits", self.ns),
                ua.QualifiedName("EngineeringUnits", 0),
                eu,
                ua.VariantType.ExtensionObject,
            )
        self.nodes[name] = node
        self.types[name] = variant

    async def scan(self, source=None, overrides=None):
        async with self.lock:
            now = datetime.now(UTC)
            stamp = max(
                now.replace(microsecond=now.microsecond // 1000 * 1000),
                self.last_scan + timedelta(milliseconds=1),
            )
            self.last_scan = stamp
            self.tick += 1
            overrides = overrides or {}
            source = source or stamp
            for index, asset in enumerate(ASSET_IDS):
                group = f"Pump_{index + 1:02d}"
                rng = np.random.default_rng([self.seed, index, self.tick])
                sample = signals(asset, np.array([self.tick * 0.01]), rng, [])
                for tag, (sensor, _, scale) in ANALOG.items():
                    await self.publish(
                        f"{group}/{tag}", round(float(sample[sensor][0]) * scale, 4), source, overrides
                    )
                await self.publish(f"{group}/Running", True, source, overrides)
                await self.publish(
                    f"{group}/HighVibrationAlarm", self.tick % 17 == index + 1, source, overrides
                )
            for name, value in self.extra.items():
                await self.publish(name, value, source, overrides)
            return self.tick

    async def publish(self, name, value, source, overrides):
        override = overrides.get(name, {})
        value = override.get("value", value)
        quality = int(override.get("quality", 0))
        status = ua.StatusCode(quality)
        if status.is_bad():
            value = None  # Per OPC UA DataValue rules, a Bad value is null on the wire.
        item = (value, quality)
        if self.last.get(name) == item:
            return
        self.last[name] = item
        variant = ua.Variant(value, self.types[name] if value is not None else ua.VariantType.Null)
        await self.nodes[name].write_value(ua.DataValue(variant, status, source))
        self.journal.append(
            dict(node=name, ts=source.isoformat(), value=value, quality=quality, tick=self.tick)
        )

    async def panel(self, reader, writer):
        status = 200
        try:
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            line, *headers = header.decode().split("\r\n")
            method, path, _ = line.split()
            length = next(
                (int(h.split(":", 1)[1]) for h in headers if h.lower().startswith("content-length:")), 0
            )
            body = json.loads(await asyncio.wait_for(reader.readexactly(length), 5)) if length else {}
            if method == "GET" and path == "/health":
                result = {"tick": self.tick}
            elif method == "GET" and path == "/journal":
                result = self.journal
            elif method == "POST" and path == "/scan" and self.manual:
                ts = datetime.fromisoformat(body["ts"]) if "ts" in body else None
                result = {"tick": await self.scan(ts, body.get("overrides"))}
            elif method == "POST" and path == "/add_tag" and self.manual:
                group, tag, unit = body["group"], body["tag"], body["unit"]
                value = float(body["value"])
                name = f"{group}/{tag}"
                async with self.lock:
                    await self.add_tag(group, tag, value, ua.VariantType.Double, unit)
                    self.extra[name] = value
                    stamp = datetime.now(UTC)
                    stamp = stamp.replace(microsecond=stamp.microsecond // 1000 * 1000)
                    await self.publish(name, value, stamp, {})
                result = {"tag": name}
            else:
                status, result = 404, {"error": "unknown panel request"}
        except (ValueError, KeyError, asyncio.IncompleteReadError, TimeoutError) as exc:
            status, result = 400, {"error": str(exc)}
        try:
            payload = json.dumps(result).encode()
            writer.write(
                f"HTTP/1.1 {status} Lab\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode()
                + payload
            )
            await writer.drain()
        finally:
            writer.close()

    async def run(self):
        await self.setup()
        async with self.server, await asyncio.start_server(self.panel, "127.0.0.1", 8480) as panel:
            if self.manual:
                await panel.serve_forever()
            else:
                while True:
                    await asyncio.sleep(1)
                    await self.scan()
                    if len(self.journal) > 10_000:
                        del self.journal[:-5_000]


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(Plc().run())
