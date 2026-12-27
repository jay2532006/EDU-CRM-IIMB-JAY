from urllib.parse import quote

import pytest
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import ExtendedKeyUsageOID

from educrm import certs, gate
from educrm.models import Device

SETTINGS = {"EDGE_SECRET": "edge-secret", "OFFICE_CIDRS": "127.0.0.1/32,10.1.0.0/16"}
CA = certs.make_ca()
_, DEVICE = certs.issue(*CA, "EduCRM device: desk", ExtendedKeyUsageOID.CLIENT_AUTH)


def headers(**changes):
    return {"x-edge-secret": "edge-secret", "x-edge-ip": "10.1.2.3", "x-edge-verify": "SUCCESS",
            "x-edge-cert": quote(DEVICE.public_bytes(Encoding.PEM).decode())} | changes


def decide(sent, settings=SETTINGS, status="approved"):
    known = Device(name="desk", fingerprint=gate.fingerprint(DEVICE), status=status) if status else None
    return gate.decide(sent, settings, lambda f: known if known and f == known.fingerprint else None)


def test_approved_device_is_allowed():
    decision = decide(headers())
    assert (decision.allowed, decision.ip, decision.device.name) == (True, "10.1.2.3", "desk")


@pytest.mark.parametrize("changes, reason", [
    ({"x-edge-secret": ""}, "untrusted_path"),
    ({"x-edge-secret": "guess"}, "untrusted_path"),
    ({"x-edge-ip": "203.0.113.9"}, "wrong_network"),
    ({"x-edge-ip": ""}, "wrong_network"),
    ({"x-edge-ip": "not an address"}, "wrong_network"),
    ({"x-edge-verify": "NONE", "x-edge-cert": ""}, "no_certificate"),
    ({"x-edge-verify": "FAILED:unable to verify the first certificate"}, "bad_certificate"),
    ({"x-edge-cert": "junk"}, "bad_certificate"),
])
def test_refusals(changes, reason):
    decision = decide(headers(**changes))
    assert (decision.allowed, decision.reason) == (False, reason)


def test_missing_identity_headers_are_refused():
    assert not decide({}).allowed


def test_empty_network_list_refuses_everyone():
    assert decide(headers(), SETTINGS | {"OFFICE_CIDRS": ""}).reason == "wrong_network"


@pytest.mark.parametrize("status, reason", [("revoked", "revoked_device"), ("pending", "pending_device"), (None, "pending_device")])
def test_only_approved_devices_pass(status, reason):
    assert decide(headers(), status=status).reason == reason
