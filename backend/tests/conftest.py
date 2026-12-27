import os

# Before any educrm import: tests never touch the demo data. Two runs at once need a different name each.
DATABASE = os.environ["EDUCRM_DB"] = "educrm_test" + os.environ.get("TEST_DB_SUFFIX", "")

import json
import uuid
from urllib.parse import quote

import psycopg
import pytest
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import ExtendedKeyUsageOID
from starlette.testclient import TestClient

from educrm import api, broker, calls, certs, core, gate, gemini, local
from educrm.adapters import LiveKit

CA = certs.make_ca()
MAIL: list[tuple] = []  # sender, recipient, subject, text
CLOSED_ROOMS: list[str] = []


def sql(query: str, *values):
    """Runs as the database owner, who can do what the api role cannot."""
    with psycopg.connect(local.owner_url(DATABASE), autocommit=True) as db:
        cursor = db.execute(query, values)
        return cursor.fetchall() if cursor.description else None


class Desk:
    """An office PC: a certificate and, unless told otherwise, an approved device row."""

    def __init__(self, name: str, status: str | None = "approved"):
        _, self.cert = certs.issue(*CA, f"EduCRM device: {name}", ExtendedKeyUsageOID.CLIENT_AUTH)
        self.id = uuid.uuid4()
        if status:
            sql("INSERT INTO crm.devices VALUES (%s, %s, %s, %s, now())", self.id, name, gate.fingerprint(self.cert), status)

    def browser(self, **headers) -> TestClient:
        return TestClient(api.app, base_url="https://testserver", raise_server_exceptions=False, headers={
            "x-edge-secret": core.config["EDGE_SECRET"], "x-edge-ip": "127.0.0.1", "x-edge-verify": "SUCCESS",
            "x-edge-path": "/", "x-edge-cert": quote(self.cert.public_bytes(Encoding.PEM).decode()),
            "origin": "https://testserver"} | headers)

    def sign_in(self, username: str) -> TestClient:
        browser = self.browser()
        reply = browser.post("/api/login", json={"username": username, "password": PASSWORD})
        assert reply.status_code == 200, reply.text
        return browser


def connect(browser: TestClient, **headers):
    """Opens the live connection. The test client uses ws://, so it would silently leave out our https-only cookie."""
    cookie = "; ".join(f"{k}={v}" for k, v in browser.cookies.items())
    return browser.websocket_connect("/api/live", headers={"cookie": cookie} | headers)


async def accepts():
    """LiveKit Cloud says yes to the key."""


async def nothing_leaves(key, body):
    raise AssertionError("A test tried to reach Google.")


@pytest.fixture(scope="session", autouse=True)
def fresh_database():
    global PASSWORD
    local.start_postgres()
    local.recreate_database()
    PASSWORD = local.demo_password()
    # The api calls the real broker code, in this process instead of over the network.
    # No test reaches LiveKit Cloud or sends mail: rooms closed and mail sent are only noted down.
    calls.livekit = LiveKit({"LIVEKIT_URL": "wss://test.livekit.cloud", "LIVEKIT_API_KEY": "key", "LIVEKIT_API_SECRET": "s" * 40})
    calls.close_room = CLOSED_ROOMS.append
    calls.livekit._ask = accepts
    calls.public_url = lambda: "https://public.test"
    broker.mail._deliver = lambda *mail: MAIL.append(mail)
    # The simulator's webhook goes straight to the api. The live tests send it through Nginx.
    outside = TestClient(api.app, base_url="https://public")

    def post(event):
        body = json.dumps({"events": [event]}).encode()
        assert outside.post("/api/public/webhooks/simulator", content=body, headers=broker.simulator.sign(body)).status_code == 200
    broker.simulator.post = post
    # Nothing goes to Google, whatever .env says. Sessions are locked by the risk rules only in the tests about them.
    core.config["AI_MODE"], core.config["GEMINI_API_KEY"], core.config["GEMINI_MODEL"] = "rules", "test-key", "test-model"
    gemini._post = nothing_leaves
    core.log_watchers.clear()
    core.broker = TestClient(broker.app, headers={"X-Internal-Secret": broker.config["INTERNAL_SECRET"]})


@pytest.fixture
def desk() -> Desk:
    return Desk(f"desk-{uuid.uuid4().hex[:6]}")


def student_of(username: str) -> str:
    return str(sql("""SELECT student_id FROM crm.assignments a JOIN crm.users u ON u.id = a.user_id
                      WHERE u.username = %s AND ended_at IS NULL ORDER BY student_id LIMIT 1""", username)[0][0])


def last_audit(action: str) -> tuple:
    """decision, reason, student id, user id"""
    return sql("SELECT decision, reason, student_id::text, user_id FROM crm.audit_events WHERE action = %s ORDER BY id DESC LIMIT 1", action)[0]
