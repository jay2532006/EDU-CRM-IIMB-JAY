"""Runs against the real processes started by demo.ps1."""

import asyncio
import re
import secrets
import ssl
import subprocess
import time
import uuid

import httpx
import psycopg
import pytest
import websockets
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import ExtendedKeyUsageOID
from dotenv import dotenv_values

from educrm import certs, local, settings

pytestmark = pytest.mark.live

OFFICE = f"https://127.0.0.1:{settings.OFFICE_PORT}"
PUBLIC = f"http://127.0.0.1:{settings.PUBLIC_PORT}"
DEVICE = (certs.CERTS / "devices" / "front-desk-1.crt", certs.CERTS / "devices" / "front-desk-1.key")
DEVICE_OF_MANAGER = (certs.CERTS / "devices" / "manager-desk.crt", certs.CERTS / "devices" / "manager-desk.key")
CRM_ROUTES = ["/api/me", "/api/login", "/api/live", "/api/audit", "/api/export", "/internal/gate", "/internal/refused", "/health", "/api/students", "/office", "/index.html"]


def office(cert=None, **kwargs):
    context = ssl.create_default_context(cafile=str(certs.CERTS / "ca.crt"))
    if cert:
        context.load_cert_chain(*map(str, cert))
    return httpx.Client(verify=context, base_url=OFFICE, **kwargs)


def test_nginx_build_has_the_modules_we_need():
    out = subprocess.run([str(local.tool("nginx")), "-V"], capture_output=True, text=True).stderr
    assert "--with-http_ssl_module" in out and "--with-http_auth_request_module" in out


def last_gate_refusal():
    with psycopg.connect(local.owner_url("educrm")) as db:
        return db.execute("SELECT reason, ip, details->>'path' FROM crm.audit_events WHERE action = 'gate' ORDER BY id DESC LIMIT 1").fetchone()


def sign_in(client, username):
    client.headers["Origin"] = str(client.base_url).rstrip("/")
    reply = client.post("/api/login", json={"username": username, "password": local.demo_password()})
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_approved_device_signs_in_and_sees_masked_contacts():
    with office(DEVICE) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/me").status_code == 401
        assert sign_in(client, "priya") == {"name": "Priya Singh", "role": "counsellor", "device": "front-desk-1"}
        found = client.post("/api/students/search", json={"name": "Rahul Sharma"}).json()["students"][0]
        assert re.fullmatch(r"•{6} \d{4}", found["phone"]) and found["email"] == "r•••@e•••.com"


def test_live_connection_works_through_nginx_and_closes_on_sign_out():
    context = ssl.create_default_context(cafile=str(certs.CERTS / "ca.crt"))
    context.load_cert_chain(*map(str, DEVICE))
    with office(DEVICE) as client:
        sign_in(client, "meera")
        cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())

        async def watch():
            async with websockets.connect(f"wss://127.0.0.1:{settings.OFFICE_PORT}/api/live", ssl=context, origin=OFFICE,
                                          additional_headers={"Cookie": cookie}) as socket:
                await asyncio.sleep(0.3)
                await asyncio.to_thread(lambda: office().get("/seen-live"))
                assert "unregistered browser" in await asyncio.wait_for(socket.recv(), 5)
                await asyncio.to_thread(lambda: client.post("/api/logout", json={}))
                await asyncio.wait_for(socket.wait_closed(), 5)
                assert socket.close_code == 4403
        asyncio.run(watch())


def test_nginx_sees_the_real_client_address():
    ip = local.lan_ip()
    assert ip != "127.0.0.1", "not on a network"
    with office() as client:
        client.get(f"https://{ip}:{settings.OFFICE_PORT}/")
    assert last_gate_refusal()[1] == ip


@pytest.mark.parametrize("path", ["/", "/api/me", "/assets/anything.js"])
def test_browser_without_a_certificate_is_refused_and_logged(path):
    with office() as client:
        reply = client.get(path)
    assert reply.status_code == 403
    assert "This device can't open EduCRM" in reply.text and "unregistered browser" in reply.text
    assert last_gate_refusal() == ("This is an unregistered browser. It has no office device certificate.", "127.0.0.1", path)


def test_certificate_from_another_authority_is_refused(tmp_path):
    key, cert = certs.issue(*certs.make_ca("Someone else"), "EduCRM device: front-desk-1", ExtendedKeyUsageOID.CLIENT_AUTH)
    files = tmp_path / "c.crt", tmp_path / "c.key"
    files[0].write_bytes(cert.public_bytes(Encoding.PEM))
    files[1].write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    with office(files) as client:
        reply = client.get("/")
    assert reply.status_code == 403 and "not issued by this office" in reply.text


def test_forged_identity_headers_are_ignored():
    pem = DEVICE[0].read_text().replace("\n", "%0A").replace(" ", "%20").replace("+", "%2B")
    forged = {"X-Edge-Verify": "SUCCESS", "X-Edge-Cert": pem, "X-Edge-Ip": "127.0.0.1", "X-Edge-Secret": "guess"}
    with office(headers=forged) as client:
        assert client.get("/api/me").status_code == 403
    assert httpx.get(f"http://127.0.0.1:{settings.API_PORT}/api/me", headers=forged).status_code == 403


@pytest.mark.parametrize("path", CRM_ROUTES)
def test_public_listener_hides_everything_else(path):
    assert httpx.get(PUBLIC + path).status_code == 404


def test_tunnel_serves_the_public_page_and_nothing_else():
    host = f"https://{local.tunnel_host()}"
    assert "EduCRM" in httpx.get(host, timeout=20).text
    assert httpx.get(f"{host}/api/me", timeout=20).status_code == 404


def test_backends_listen_on_loopback_only():
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    for port in (settings.API_PORT, settings.BROKER_PORT, settings.PG_PORT, settings.PUBLIC_PORT):
        assert set(re.findall(rf"TCP\s+(\S+):{port}\s+\S+\s+LISTENING", out)) == {"127.0.0.1"}


def test_broker_refuses_calls_without_the_internal_secret():
    url = f"http://127.0.0.1:{settings.BROKER_PORT}/health"
    assert httpx.get(url).status_code == 403
    assert httpx.get(url, headers={"X-Internal-Secret": local.secret("broker", "INTERNAL_SECRET")}).status_code == 200


def test_api_is_never_given_vault_secrets():
    loaded = settings.load("api")
    assert not [k for k in loaded if "VAULT" in k or k.startswith(("SMTP_", "IMAP_"))]


def test_no_secret_reaches_a_log_or_the_built_frontend():
    values = {v for f in settings.SECRETS.glob("*.env") for v in dotenv_values(f).values()}
    values |= {v for k, v in dotenv_values(settings.ROOT / ".env").items() if v and k.endswith(("_KEY", "_SECRET", "_PASSWORD"))}
    files = [f for d in (settings.LOCAL / "logs", settings.LOCAL / "nginx" / "logs", settings.ROOT / "web" / "dist")
             for f in d.rglob("*") if f.is_file()]
    assert len(files) > 5
    for f in files:
        text = f.read_text("utf-8", errors="ignore")
        assert not [1 for v in values if v in text], f"secret found in {f.name}"


def test_git_ignores_every_secret_file():
    paths = [".env", ".local/secrets/api.env", ".local/secrets/broker.env", ".local/certs/ca.key", ".local/share.html"]
    out = subprocess.run(["git", "check-ignore", *paths], cwd=settings.ROOT, capture_output=True, text=True).stdout
    assert out.split() == paths


def test_one_visitor_cannot_flood_the_enquiry_form():
    with httpx.Client(base_url=PUBLIC) as client:
        def send(visitor):
            return client.post("/api/public/enquiry", json={}, headers={"CF-Connecting-IP": visitor}).status_code
        replies = [send("198.51.100.9") for _ in range(20)]
        assert replies[0] == 422 and replies[-1] == 429, "an empty form stores nothing, so 422 means it got through"
        assert send("198.51.100.10") == 422, "another visitor is not affected"


# ---------- channels, through the real edge ----------

def enquire(visitor, **changes):
    n = secrets.randbelow(10**5)
    body = {"key": str(uuid.uuid4()), "name": "Live Test", "course": "MBA", "language": "Hindi", "phone": f"+91 00000 {n:05}", "email": f"live{n}@example.com",
            "message": "Hello", "consent": [], "is_minor": False} | changes
    reply = httpx.post(PUBLIC + "/api/public/enquiry", json=body, headers={"CF-Connecting-IP": visitor})
    assert reply.status_code == 200, reply.text
    return reply.json()["chat"], body


def test_visitor_chat_updates_live_through_nginx():
    token, body = enquire("198.51.100.20")

    async def watch():
        async with websockets.connect(PUBLIC.replace("http", "ws") + "/api/public/chat/live") as socket:
            await socket.send(token)
            assert "ready" in await asyncio.wait_for(socket.recv(), 5)

            def reply():
                with office(DEVICE_OF_MANAGER) as client:
                    sign_in(client, "meera")
                    student = client.post("/api/students/search", json={"name": "Live Test"}).json()["students"][0]
                    assert client.post(f"/api/students/{student['id']}/messages", json={"channel": "webchat", "text": "Hello from the office"}).status_code == 200
            await asyncio.to_thread(reply)
            assert "changed" in await asyncio.wait_for(socket.recv(), 5)
    asyncio.run(watch())
    texts = [m["text"] for m in httpx.post(PUBLIC + "/api/public/chat", json={"token": token}).json()["messages"]]
    assert texts == ["Hello", "Hello from the office"]


@pytest.mark.parametrize("channel", ["whatsapp", "sms", "call", "email"])
def test_simulator_page_brings_events_in_through_the_real_route(channel):
    """WhatsApp, SMS and phone: broker, signed webhook, Nginx, api. Email: SMTP into Mailpit and read back."""
    enquire("198.51.100.21")
    text = f"Live {uuid.uuid4().hex[:8]}"
    with office(DEVICE_OF_MANAGER) as client:
        sign_in(client, "meera")
        student = client.post("/api/students/search", json={"name": "Live Test"}).json()["students"][0]["id"]
        assert client.post("/api/simulator", json={"student_id": student, "channel": channel, "text": text}, timeout=20).status_code == 200
        deadline = time.monotonic() + 10
        while not (found := [i for i in client.get(f"/api/students/{student}/timeline").json()["items"] if i["text"] and text in i["text"]]) and time.monotonic() < deadline:
            time.sleep(0.3)
        assert found and (found[0]["channel"], found[0]["is_simulated"]) == (channel, channel != "email")


def test_unsigned_webhook_is_refused_from_outside():
    assert httpx.post(PUBLIC + "/api/public/webhooks/simulator", json={"events": []}).status_code == 401


def test_mailbox_is_locked():
    assert httpx.get(f"http://127.0.0.1:{settings.MAILPIT_PORT}/api/v1/messages").status_code == 401
