"""The contact vault, the audit chain, and the scan for leaked contacts."""

import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from conftest import Desk, connect, sql, student_of
from cryptography.exceptions import InvalidTag
from starlette.testclient import TestClient

from educrm import api, broker, core, local, redact, settings
from educrm.vault import normalise


# ---------- vault ----------

def as_role(role, process, key, query):
    with psycopg.connect(settings.database_url(role, local.secret(process, key)).replace("+psycopg", "")) as db:
        db.execute(query)


@pytest.mark.parametrize("query", ["SELECT * FROM vault.contacts", "SELECT * FROM vault.student_contacts", "UPDATE crm.audit_events SET reason = ''",
                                   "DELETE FROM crm.audit_events", "TRUNCATE crm.audit_events", "ALTER TABLE crm.audit_events DISABLE TRIGGER ALL",
                                   "DELETE FROM crm.students", "UPDATE crm.users SET role = 'manager'"])
def test_api_role_cannot_reach_the_vault_or_change_the_log(query):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_role("educrm_api", "api", "CRM_DB_PASSWORD", query)


def test_broker_role_cannot_read_the_crm():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_role("educrm_broker", "broker", "VAULT_DB_PASSWORD", "SELECT * FROM crm.students")


def store(student_id, value, kind="phone"):
    with broker.engine.begin() as db:
        return broker.vault.store(db, student_id, kind, value, False)


def test_contacts_are_encrypted_and_shared_ones_stay_separate_students():
    brother, sister = uuid.uuid4(), uuid.uuid4()
    assert store(brother, "+91 98111 22333") == store(sister, "098111-22333") == "•••••• 2333"
    rows = sql("SELECT contact_id FROM vault.student_contacts WHERE student_id IN (%s, %s)", brother, sister)
    assert len(rows) == 2 and len(set(rows)) == 1
    with broker.engine.begin() as db:
        assert broker.vault.reveal(db, rows[0][0]) == "+919811122333"
    stored = b"".join(bytes(v) for r in sql("SELECT nonce, ciphertext, match_key FROM vault.contacts") for v in r)
    assert b"9811122333" not in stored
    nonces = [bytes(r[0]) for r in sql("SELECT nonce FROM vault.contacts")]
    assert len(nonces) == len(set(nonces))


def test_ciphertext_moved_to_another_row_does_not_decrypt():
    store(uuid.uuid4(), "+91 98111 00001"), store(uuid.uuid4(), "+91 98111 00002")
    (a,), (b,) = sql("SELECT id FROM vault.contacts ORDER BY created_at DESC LIMIT 2")
    keep = sql("SELECT nonce, ciphertext FROM vault.contacts WHERE id = %s", b)[0]
    sql("UPDATE vault.contacts SET (nonce, ciphertext) = (SELECT nonce, ciphertext FROM vault.contacts WHERE id = %s) WHERE id = %s", a, b)
    with pytest.raises(InvalidTag), broker.engine.begin() as db:
        broker.vault.reveal(db, b)
    sql("UPDATE vault.contacts SET nonce = %s, ciphertext = %s WHERE id = %s", *keep, b)


@pytest.mark.parametrize("typed", ["+91 98765 43210", "98765 43210", "098765-43210", "0091 98765 43210", "91 9876543210", "(098765) 43210"])
def test_phone_spellings_match(typed):
    assert normalise("phone", typed) == "+919876543210"


@pytest.mark.parametrize("typed", ["", "12345", "+91 12345", "98765 432101", "phone"])
def test_bad_numbers_are_refused(typed):
    with pytest.raises(ValueError):
        normalise("phone", typed)


# ---------- redaction ----------

@pytest.mark.parametrize("written", [
    "98765 43210", "9876543210", "+91 98765 43210", "+91-98765-43210", "091 98765 43210"[1:], "98.76.54.32.10", "9 8 7 6 5 4 3 2 1 0",
    "+91 00000 12345", "+1 415 555 2671", "0091 98765 43210", "rahul.s+x@example.com", "RAHUL @ EXAMPLE.co.in", "९८७६५४३२१०"])
def test_contacts_in_text_are_hidden(written):
    for text in (f"call {written}.", f"{written}: ring me", f"ph{written} ok" if "@" not in written else f"to {written}"):
        safe, found = redact.redact(text)
        assert redact.HIDDEN in safe and not re.search(r"\d{3}|@", safe), safe
        assert len(found) == 1


@pytest.mark.parametrize("text", ["Fees are 100000 rupees", "2026-12-27 14:19:46", "the 2026-27 batch", "Rank 12345 in CSE 2026", "Pay 1,20,000 by 15/01/2027"])
def test_ordinary_numbers_survive(text):
    assert redact.redact(text) == (text, [])


# ---------- audit chain ----------

def test_concurrent_writes_make_one_unbroken_chain():
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda n: core.audit.write("test", "allowed", f"Event {n}"), range(60)))
    assert core.audit.verify()["ok"]


@pytest.fixture
def middle_row():
    """A row with neighbours. Whatever a test does to the log is undone afterwards."""
    for n in range(5):
        core.audit.write("test", "allowed", f"Row {n}")
    sql("CREATE TABLE public.keep AS SELECT * FROM crm.audit_events")
    yield sql("SELECT max(id) - 2 FROM crm.audit_events")[0][0]
    sql("TRUNCATE crm.audit_events")
    sql("INSERT INTO crm.audit_events SELECT * FROM public.keep")
    sql("DROP TABLE public.keep")
    assert core.audit.verify()["ok"]


@pytest.mark.parametrize("change", ["reason = 'Nothing to see'", "decision = 'refused'", "student_id = gen_random_uuid()", "at = at + interval '1 second'",
                                    "ip = '10.0.0.9'", "details = '{\"a\": 1}'"])
def test_edited_row_is_named(middle_row, change):
    sql(f"UPDATE crm.audit_events SET {change} WHERE id = %s", middle_row)
    result = core.audit.verify()
    assert (result["ok"], result["broken_row"]) == (False, middle_row)


def test_deleted_rows_are_named(middle_row):
    sql("DELETE FROM crm.audit_events WHERE id = %s", middle_row)
    assert core.audit.verify()["broken_row"] == middle_row


def test_deleted_newest_rows_are_named(middle_row):
    sql("DELETE FROM crm.audit_events WHERE id > %s", middle_row)
    assert core.audit.verify()["broken_row"] == middle_row + 1


def test_an_admin_who_rebuilds_the_whole_chain_is_still_caught(middle_row):
    from sqlalchemy.orm import Session

    from educrm.audit import chain_hash
    from educrm.models import AuditEvent
    with Session(local.owner_engine()) as db:
        previous = db.get(AuditEvent, middle_row).prev_hash
        for row in range(middle_row, middle_row + 3):
            event = db.get(AuditEvent, row)
            if row == middle_row:
                event.reason = "Rewritten"
            event.prev_hash, event.hash = previous, chain_hash(previous, event)
            previous = event.hash
        db.commit()
    result = core.audit.verify()
    assert result["broken_row"] == middle_row and "checkpoint" in result["why"]


# ---------- leak scan ----------

# FastAPI keeps an included router as one entry, so open those up. A new route is scanned without anyone adding it here.
ROUTES = [r for top in api.app.routes for r in (top.original_router.routes if hasattr(top, "original_router") else [top])]

PHONE, EMAIL = "98765 01234", "planted.person@example.org"


def enquiry(**changes) -> dict:
    return {"key": str(uuid.uuid4()), "name": f"Asha {PHONE}", "course": "BBA", "language": "Hindi", "message": f"I am {EMAIL}, call {PHONE}",
            "consent": ["email"], "is_minor": False} | changes


def leaks(text: str) -> bool:
    squeezed = re.sub(r"[\s\-.()+]", "", text)
    return "9876501234" in squeezed or EMAIL in text.lower() or "plantedperson" in squeezed.lower()


@pytest.mark.parametrize("username", ["priya", "arjun", "meera"])
def test_no_raw_contact_escapes_anywhere(caplog, monkeypatch, username):
    caplog.set_level(logging.DEBUG)
    logs = []

    class Collect(logging.Handler):
        def emit(self, record):
            logs.append(self.format(record))
    collector = Collect()
    collector.setFormatter(redact.SafeFormatter("%(name)s %(message)s"))
    logging.getLogger().addHandler(collector)

    student, session = student_of("priya"), str(uuid.uuid4())
    soon = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
    planted = [{"kind": "phone", "value": PHONE}, {"kind": "email", "value": EMAIL}]
    chat = TestClient(api.app, base_url="https://public").post("/api/public/enquiry", json=enquiry(phone=PHONE)).json()["chat"]
    monkeypatch.setitem(broker.config, "TEST_RECIPIENTS", EMAIL)
    monkeypatch.setattr(broker.mail, "fetch", lambda: [{"handle": "1", "id": uuid.uuid4().hex, "sender": EMAIL, "name": f"Asha {PHONE}", "proven": True,
                                                        "text": f"Ring {PHONE}, {EMAIL}"}])
    monkeypatch.setattr(broker.mail, "done", lambda handles: None)
    bodies = [{}, {"name": PHONE}, {"name": EMAIL, "page": PHONE}, {"username": EMAIL, "password": PHONE}, {"reason": f"Call {PHONE}", "user_id": EMAIL},
              {"reason": f"He is on {PHONE}, {EMAIL}", "user_id": str(sql("SELECT id FROM crm.users WHERE username = 'priya'")[0][0])},
              {"text": f"Ring {PHONE} or {EMAIL}"}, {"expected": "New", "to": "Lost", "reason": f"Moved to {PHONE}"}, {"student_id": PHONE},
              *({"channel": c, "text": f"Ring {PHONE} or {EMAIL}", "student_id": student, "granted": True} for c in ("webchat", "email", "whatsapp", "sms", "call")),
              *({"kind": k, "via": v} for k in ("call", "video") for v in ("webchat", "email")),
              {"token": chat, "text": f"I am on {PHONE}, {EMAIL}"}, {"token": PHONE, "text": EMAIL}, {"secret": PHONE},
              enquiry(phone=PHONE, email=EMAIL), enquiry(phone=EMAIL), enquiry(phone=PHONE, course=EMAIL),
              {"what": f"Call {PHONE}", "due_at": "2099-01-01T10:00:00+05:30"}, {"what": f"Call {PHONE}, {EMAIL}", "due_at": soon}, {"what": PHONE, "due_at": EMAIL, "source": PHONE},
              {"key": PHONE, "value": 1}, {"key": "seats", "value": PHONE}, {"key": "seats", "value": 9876501234}, {"key": "sms", "value": 7},
              *planted, {"kind": EMAIL, "value": PHONE}, {"kind": "phone", "value": EMAIL}, {"kind": "email", "value": PHONE}]
    seen, visited = [], set()
    with connect(Desk(f"watcher-{username}").sign_in("meera")) as socket:
        browser = Desk(f"scan-{username}").sign_in(username)
        for body in planted:
            assert "•••" in browser.post(f"/api/students/{student}/contacts", json=body).text
        for route in ROUTES:
            if route.path in ("/api/live", "/api/logout", "/api/public/chat/live"):
                visited.add(route.path)
                continue
            visited.add(route.path)
            for value in (student, PHONE, EMAIL) if "{" in route.path else (student,):
                path = re.sub(r"\{(student_id|device_id|session_id|review_id|call_id|followup_id|alert_id)\}", lambda m: value, route.path)
                path = path.replace("{verdict}", "same").replace("{decision}", "approve").replace("{change}", "unlock")
                for method in route.methods - {"HEAD"}:
                    # Every body on a real record. A contact in the address needs only a few: those requests stop at the ID.
                    for body in [None] if method == "GET" else bodies if value == student else bodies[:3]:
                        if route.path == "/api/login":
                            body = body | {"username": EMAIL}
                        reply = browser.request(method, path, json=body, headers={"x-edge-path": f"/{PHONE}"})
                        seen.append((f"{username} {method} {route.path}", reply.text + str(reply.headers)))
                        assert reply.status_code != 500, (method, route.path, body)
        core.audit.write("test", "refused", "End of scan")
        while (message := socket.receive_json()).get("event", {}).get("reason") != "End of scan":
            seen.append(("live", str(message)))
        assert [s for s in seen if s[0] == "live"]

    logging.getLogger().removeHandler(collector)
    assert visited == {r.path for r in ROUTES}
    assert len(seen) > 150 and "/api/students/{student_id}/timeline" in visited and "/api/public/enquiry" in visited
    seen += [("log", line) for line in logs]
    seen += [("checkpoint", settings.CHECKPOINTS.read_text())]
    for (table,) in sql("SELECT tablename FROM pg_tables WHERE schemaname = 'crm'"):
        seen += [(f"table {table}", str(row)) for row in sql(f"SELECT t::text FROM crm.{table} t")]
    assert not [where for where, text in seen if leaks(text)]


def test_a_crash_does_not_log_the_contact():
    try:
        raise RuntimeError(f"Could not reach {PHONE} or {EMAIL}")
    except RuntimeError:
        import sys
        record = logging.LogRecord("x", logging.ERROR, "", 0, "Failed for %s", (PHONE,), sys.exc_info())
    line = redact.SafeFormatter("%(message)s").format(record)
    assert not leaks(line) and "RuntimeError" in line
