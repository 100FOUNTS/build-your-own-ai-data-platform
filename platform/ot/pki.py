"""Provision the PLC and gateway application certificates for this local lab."""

from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import os
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SERVER_URI = "urn:plt01:station-a:plc:server"
GATEWAY_URI = "urn:plt01:station-a:gateway"


def make_cert(
    name: str, uri: str, hosts: tuple[str, ...] = ("localhost",), days: int = 825
) -> tuple[bytes, bytes]:
    """Returns (certificate PEM, private key PEM): RSA 2048, SHA-256, valid for OPC UA Basic256Sha256."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "plant"),
            x509.NameAttribute(NameOID.COMMON_NAME, name),
        ]
    )
    sans: list[x509.GeneralName] = [x509.UniformResourceIdentifier(uri)]
    for host in hosts:
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(host)))
        except ValueError:
            sans.append(x509.DNSName(host))
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=True,
                data_encipherment=True,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH, ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    return (
        cert.public_bytes(serialization.Encoding.PEM),
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ),
    )


def write_pair(
    folder: Path, name: str, uri: str, hosts: tuple[str, ...] = ("localhost",)
) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    cert, key = make_cert(name, uri, hosts)
    (folder / "cert.pem").write_bytes(cert)
    key_path = folder / "key.pem"
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(key)
    return folder / "cert.pem", folder / "key.pem"


def describe(path: Path) -> str:
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    uris = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
        x509.UniformResourceIdentifier
    )
    return f"{path}: uri={uris} not_after={cert.not_valid_after_utc:%Y-%m-%d} sha256={cert.fingerprint(hashes.SHA256()).hex()}"


def provision(folder: Path) -> None:
    server = folder / "server"
    gateway = folder / "gateway"
    trusted = folder / "trusted"
    if not (server / "cert.pem").is_file() or not (server / "key.pem").is_file():
        write_pair(server, "ot-plc", SERVER_URI, ("ot-plc", "localhost", "127.0.0.1"))
    if not (gateway / "cert.pem").is_file() or not (gateway / "key.pem").is_file():
        write_pair(gateway, "station-edge", GATEWAY_URI)
    trusted.mkdir(parents=True, exist_ok=True)
    (trusted / "gateway.pem").write_bytes((gateway / "cert.pem").read_bytes())
    (gateway / "plc.pem").write_bytes((server / "cert.pem").read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    init = commands.add_parser(
        "init", help="provision the two lab identities and pin their public certificates"
    )
    init.add_argument("folder", type=Path)
    show = commands.add_parser("show", help="print application URI, expiry and fingerprint")
    show.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.cmd == "init":
        provision(args.folder)
    else:
        print(describe(args.path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
