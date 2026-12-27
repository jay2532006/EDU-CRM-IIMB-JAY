"""Office certificate authority, server certificate and device certificates."""

import datetime as dt
import ipaddress
import secrets

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    BestAvailableEncryption, Encoding, NoEncryption, PrivateFormat, load_pem_private_key, pkcs12)
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from .gate import fingerprint
from .settings import LOCAL

CERTS = LOCAL / "certs"
PRIVATE_NETS = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _builder(subject: str, issuer: x509.Name, public_key, days: int) -> x509.CertificateBuilder:
    now = dt.datetime.now(dt.timezone.utc)
    return (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(issuer).public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=days)))


def _save_key(path, key) -> None:
    path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))


def make_ca(common_name: str = "EduCRM Demo Office CA"):
    key = ec.generate_private_key(ec.SECP256R1())
    # Name constraints: even if this CA is trusted on a PC, it cannot vouch for real websites.
    constraints = x509.NameConstraints(
        [x509.DNSName("localhost")] + [x509.IPAddress(ipaddress.ip_network(n)) for n in PRIVATE_NETS], None)
    cert = (_builder(common_name, _name(common_name), key.public_key(), 365)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(constraints, critical=True)
            .sign(key, hashes.SHA256()))
    return key, cert


def issue(ca_key, ca_cert, common_name: str, usage, addresses: list[str] = ()):
    key = ec.generate_private_key(ec.SECP256R1())
    builder = (_builder(common_name, ca_cert.subject, key.public_key(), 90)
               .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
               .add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False))
    if addresses:
        names = [x509.DNSName("localhost")] + [x509.IPAddress(ipaddress.ip_address(a)) for a in addresses]
        builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
    return key, builder.sign(ca_key, hashes.SHA256())


def load_ca():
    return (load_pem_private_key((CERTS / "ca.key").read_bytes(), None),
            x509.load_pem_x509_certificate((CERTS / "ca.crt").read_bytes()))


def ensure_ca() -> None:
    if not (CERTS / "ca.key").exists():
        key, cert = make_ca()
        _save_key(CERTS / "ca.key", key)
        (CERTS / "ca.crt").write_bytes(cert.public_bytes(Encoding.PEM))


def ensure_server(lan_ip: str) -> None:
    """Reissue the server certificate when this PC's address changes or expiry is near."""
    path = CERTS / "server.crt"
    if path.exists():
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        covered = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)
        fresh = cert.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)
        if ipaddress.ip_address(lan_ip) in covered and fresh:
            return
    key, cert = issue(*load_ca(), "EduCRM office server", ExtendedKeyUsageOID.SERVER_AUTH, sorted({"127.0.0.1", lan_ip}))
    _save_key(CERTS / "server.key", key)
    path.write_bytes(cert.public_bytes(Encoding.PEM))


def issue_device(name: str) -> tuple[str, str]:
    """Issues a device certificate. Returns its fingerprint and the password of its .p12 file."""
    if not name.replace("-", "").isalnum():
        raise SystemExit("Use only letters, digits and dashes in a device name.")
    folder = CERTS / "devices"
    folder.mkdir(parents=True, exist_ok=True)
    ca_key, ca_cert = load_ca()
    # The colon and spaces stop OpenSSL from testing this name against the CA's DNS constraint.
    key, cert = issue(ca_key, ca_cert, f"EduCRM device: {name}", ExtendedKeyUsageOID.CLIENT_AUTH)
    password = secrets.token_urlsafe(9)
    _save_key(folder / f"{name}.key", key)
    (folder / f"{name}.crt").write_bytes(cert.public_bytes(Encoding.PEM))
    (folder / f"{name}.p12").write_bytes(pkcs12.serialize_key_and_certificates(
        name.encode(), key, cert, [ca_cert], BestAvailableEncryption(password.encode())))
    (folder / f"{name}.password.txt").write_text(password, "utf-8")
    return fingerprint(cert), password
