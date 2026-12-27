"""The office gate: network, certificate and device, checked on every office request."""

import hashlib
import hmac
import ipaddress
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

from .models import Device

REASONS = {
    "ok": "Approved device.",
    "untrusted_path": "This request did not come through the office entrance.",
    "wrong_network": "This connection is not on the office network.",
    "no_certificate": "This is an unregistered browser. It has no office device certificate.",
    "bad_certificate": "The certificate from this browser was not issued by this office.",
    "pending_device": "This device is waiting for a manager to approve it.",
    "revoked_device": "A manager has revoked this device.",
}


@dataclass(frozen=True)
class Decision:
    reason: str
    ip: str
    device: Device | None = None
    certificate: x509.Certificate | None = None

    @property
    def allowed(self) -> bool:
        return self.reason == "ok"


def fingerprint(cert: x509.Certificate) -> str:
    return hashlib.sha256(cert.public_bytes(Encoding.DER)).hexdigest()


def certificate_name(cert: x509.Certificate) -> str:
    return cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value.removeprefix("EduCRM device: ")


def on_office_network(ip: str, cidrs: str) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in ipaddress.ip_network(c.strip(), strict=False) for c in cidrs.split(",") if c.strip())


def decide(headers, settings: dict[str, str], find_device: Callable[[str], Device | None]) -> Decision:
    ip = headers.get("x-edge-ip", "")
    if not hmac.compare_digest(headers.get("x-edge-secret", "").encode(), settings["EDGE_SECRET"].encode()):
        return Decision("untrusted_path", "unknown")
    if not on_office_network(ip, settings.get("OFFICE_CIDRS", "")):
        return Decision("wrong_network", ip)
    verify = headers.get("x-edge-verify", "NONE")
    if verify == "NONE":
        return Decision("no_certificate", ip)
    if verify != "SUCCESS":
        return Decision("bad_certificate", ip)
    try:
        cert = x509.load_pem_x509_certificate(unquote(headers.get("x-edge-cert", "")).encode())
    except ValueError:
        return Decision("bad_certificate", ip)
    device = find_device(fingerprint(cert))
    if device and device.status == "approved":
        return Decision("ok", ip, device, cert)
    return Decision("revoked_device" if device and device.status == "revoked" else "pending_device", ip, device, cert)
