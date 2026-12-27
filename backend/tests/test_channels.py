"""Seven channels, consent, calls, webhooks and the visitor's chat."""

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from conftest import CLOSED_ROOMS, MAIL, Desk, last_audit, sql
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from educrm import api, broker, messages
from educrm.adapters import Email, read_email

public = TestClient(api.app, base_url="https://public")
numbers = iter(range(10000, 20000))


class Lead:
    """Someone who filled in the public form and now has a chat."""

    def __init__(self, browser, name="Channel Test", **changes):
        n = next(numbers)
        self.phone, self.email = f"+91 00000 {n}", f"lead{n}@example.com"
        body = {"key": str(uuid.uuid4()), "name": name, "course": "B.Tech CSE", "language": "Hindi", "phone": self.phone, "email": self.email,
                "message": "Hello", "consent": ["whatsapp", "sms", "email", "call"], "is_minor": False} | changes
        self.token = public.post("/api/public/enquiry", json=body).json()["chat"]
        self.id = str(sql("SELECT student_id FROM crm.communication_events WHERE provider_event_id = %s", body["key"])[0][0])
        sql("UPDATE crm.assignments SET user_id = (SELECT id FROM crm.users WHERE username = 'priya') WHERE student_id = %s", self.id)
        self.browser = browser

    def post(self, path, **body):
        return self.browser.post(f"/api/students/{self.id}/{path}", json=body)

    def timeline(self):
        return [i for i in self.browser.get(f"/api/students/{self.id}/timeline").json()["items"] if i["kind"] == "message"]

    def chat(self, **body):
        return public.post("/api/public/chat", json={"token": self.token} | body)


@pytest.fixture
def priya(desk):
    return desk.sign_in("priya")


@pytest.fixture
def lead(priya):
    return Lead(priya)


@pytest.fixture
def inbox(monkeypatch):
    """Emails waiting in the office mailbox."""
    waiting = []
    monkeypatch.setattr(broker.mail, "fetch", lambda: [dict(m) for m in waiting])
    monkeypatch.setattr(broker.mail, "done", lambda handles: waiting.clear())
    return waiting


def mail_from(sender, text="Hello", proven=True):
    return {"handle": "1", "id": uuid.uuid4().hex, "sender": sender, "name": "Someone", "text": text, "proven": proven}


# ---------- one timeline ----------

def test_all_seven_channels_land_on_one_timeline(lead, inbox, desk):
    for channel in ("whatsapp", "sms", "call"):
        assert lead.browser.post("/api/simulator", json={"student_id": lead.id, "channel": channel, "text": f"By {channel}"}).status_code == 200
    inbox.append(mail_from(lead.email, "By email"))
    messages.fetch_mail()
    lead.chat(text="By web chat")
    call = lead.post("calls", kind="video", via="webchat").json()
    assert public.post("/api/public/chat/join", json={"token": lead.token, "call_id": call["id"]}).status_code == 200
    assert lead.browser.post(f"/api/calls/{call['id']}/end").status_code == 200
    # At the desk the number is typed, so a person confirms that it is the same student.
    visit = {"key": str(uuid.uuid4()), "name": "Channel Test", "course": "B.Tech CSE", "language": "Hindi", "phone": lead.phone, "message": "By walk-in", "consent": [],
             "is_minor": False}
    assert lead.browser.post("/api/walkins", json=visit).json()["counsellor"]
    assert lead.browser.post("/api/walkins", json=visit).json()["again"]
    manager = Desk("boss").sign_in("meera")
    review = next(r for r in manager.get("/api/reviews").json() if lead.id in [m["id"] for m in r["matches"]])
    assert manager.post(f"/api/reviews/{review['id']}/same", json={"student_id": lead.id}).status_code == 200
    items = lead.timeline()
    assert {i["channel"] for i in items} == {"call", "whatsapp", "sms", "email", "webchat", "video", "walkin"}
    assert {i["channel"] for i in items if i["is_simulated"]} == {"call", "whatsapp", "sms"}
    assert next(i for i in items if i["channel"] == "video")["text"] == "Video call, 1 minute."


# ---------- webhooks ----------

def event(lead, **changes):
    return {"id": str(uuid.uuid4()), "type": "message", "channel": "whatsapp", "from": lead.phone, "name": "X", "text": "Once only"} | changes


def test_same_webhook_five_times_is_one_event(lead):
    body = json.dumps({"events": [event(lead)]}).encode()
    with ThreadPoolExecutor(5) as pool:
        replies = list(pool.map(lambda _: public.post("/api/public/webhooks/simulator", content=body, headers=broker.simulator.sign(body)).status_code, range(5)))
    assert replies == [200] * 5 and [i["text"] for i in lead.timeline()].count("Once only") == 1


@pytest.mark.parametrize("spoil", [
    lambda h, b: ({}, b), lambda h, b: (h | {"X-Webhook-Signature": "0" * 64}, b), lambda h, b: (h, b.replace(b"Once", b"Evil")),
    lambda h, b: (h | {"X-Webhook-Timestamp": str(int(time.time()) + 1)}, b), lambda h, b: (broker.simulator.sign(b, int(time.time()) - 301), b)])
def test_bad_or_old_signatures_are_refused_and_audited(lead, spoil):
    body = json.dumps({"events": [event(lead)]}).encode()
    headers, sent = spoil(broker.simulator.sign(body), body)
    assert public.post("/api/public/webhooks/simulator", content=sent, headers=headers).status_code == 401
    assert last_audit("webhook")[0] == "refused" and len(lead.timeline()) == 1


# ---------- sending and consent ----------

def test_simulated_messages_are_reported_delivered(lead):
    reply = lead.post("messages", channel="whatsapp", text="Hello from 98765 43210")
    assert reply.json() == {"status": "sent", "why": "", "contacts_hidden": 1}
    deadline = time.monotonic() + 5
    while (newest := lead.timeline()[0])["status"] == "sent" and time.monotonic() < deadline:
        time.sleep(0.2)
    assert (newest["status"], newest["is_simulated"], newest["text"], newest["staff"]) == ("delivered", True, "Hello from [contact hidden]", "Priya Singh")


def test_email_goes_only_to_test_recipients(lead, monkeypatch):
    MAIL.clear()
    assert lead.post("messages", channel="email", text="Hi").json()["why"] == "Blocked: not a test recipient"
    assert not MAIL and lead.timeline()[0]["status"] == "blocked"
    monkeypatch.setitem(broker.config, "TEST_RECIPIENTS", f"other@example.com, {lead.email.upper()}")
    assert lead.post("messages", channel="email", text="Hi").json()["status"] == "delivered"
    assert [(m[1], m[3]) for m in MAIL] == [(lead.email, "Hi")]


@pytest.mark.parametrize("channel", ["webchat", "whatsapp", "sms", "email"])
def test_withdrawn_consent_blocks_sending_and_says_why(lead, channel):
    MAIL.clear()
    assert lead.post("consent", channel=channel, granted=False).status_code == 200
    before = len(lead.timeline())
    tries = [("messages", {"channel": channel, "text": "Hi"})]
    if channel in ("webchat", "email"):  # The two ways an invitation really arrives.
        tries.append(("calls", {"kind": "video", "via": channel}))
    for path, body in tries:
        reply = lead.post(path, **body)
        assert reply.status_code == 409 and "has withdrawn it" in reply.text
        assert last_audit("student." + path[:-1])[0] == "refused"
    assert len(lead.timeline()) == before and not MAIL
    lead.post("consent", channel=channel, granted=True)
    assert lead.post("messages", channel=channel, text="Hi").status_code == 200


def test_never_agreed_and_no_guardian_block_too(priya):
    quiet = Lead(priya, consent=[])
    assert "has not agreed to contact by SMS" in quiet.post("messages", channel="sms", text="Hi").text
    assert quiet.post("calls", kind="call", via="webchat").status_code == 409
    assert quiet.post("messages", channel="webchat", text="Hi").status_code == 200, "the student opened this chat"
    sql("UPDATE crm.students SET is_minor = true, guardian_consent = false WHERE id = %s", quiet.id)
    assert "no guardian has agreed" in quiet.post("messages", channel="webchat", text="Hi").text


def test_vault_down_leaves_a_failed_message_not_a_lost_one(lead, monkeypatch):
    monkeypatch.setattr(broker.mail, "send", lambda *a: 1 / 0)
    monkeypatch.setattr(messages.core, "broker", TestClient(broker.app, headers={"X-Internal-Secret": "wrong"}))
    assert lead.post("messages", channel="email", text="Hi").status_code == 503
    assert lead.timeline()[0]["status"] == "failed"


# ---------- the visitor's chat ----------

def test_chat_goes_both_ways_and_shows_nothing_else(lead):
    lead.post("notes", text="Private: father is worried")
    lead.post("messages", channel="whatsapp", text="Not for the chat")
    lead.post("messages", channel="webchat", text="How can I help?")
    key = str(uuid.uuid4())
    for _ in range(3):
        reply = lead.chat(text="My number is 98765 43210", key=key)
    assert [(m["from"], m["text"]) for m in reply.json()["messages"]] == [(None, "Hello"), ("Priya", "How can I help?"), (None, "My number is [contact hidden]")]


def test_a_joined_record_does_not_open_the_other_persons_chat(lead, desk):
    lead.chat(text="A private worry")
    twin = Lead(lead.browser, phone=lead.phone, email="")
    manager = Desk("boss").sign_in("meera")
    review = next(r for r in manager.get("/api/reviews").json() if r["student"]["id"] == twin.id)
    assert manager.post(f"/api/reviews/{review['id']}/same", json={"student_id": lead.id}).status_code == 200
    assert "A private worry" not in twin.chat().text and len(lead.timeline()) == 3
    assert twin.chat(text="Still here").status_code == 200 and lead.timeline()[0]["text"] == "Still here"


def test_chat_needs_its_token_and_expires(lead):
    assert public.post("/api/public/chat", json={"token": "guess"}).status_code == 404
    sql("UPDATE crm.chat_sessions SET expires_at = now() WHERE student_id = %s", lead.id)
    assert lead.chat().status_code == 404
    assert "no open web chat" in lead.post("messages", channel="webchat", text="Hi").text


def test_visitor_hears_about_a_reply_live(lead):
    other = Lead(lead.browser)
    with public.websocket_connect("/api/public/chat/live") as mine, public.websocket_connect("/api/public/chat/live") as theirs:
        for socket, who in ((mine, lead), (theirs, other)):
            socket.send_text(who.token)
            assert socket.receive_json() == {"type": "ready"}
        lead.post("messages", channel="webchat", text="Hi")
        assert mine.receive_json() == {"type": "changed"}
        other.post("messages", channel="webchat", text="Hi")
        assert theirs.receive_json() == {"type": "changed"}
    with pytest.raises(WebSocketDisconnect), public.websocket_connect("/api/public/chat/live") as socket:
        socket.send_text("guess")
        socket.receive_json()


# ---------- calls ----------

def start(lead, kind="video", via="webchat"):
    reply = lead.post("calls", kind=kind, via=via)
    assert reply.status_code == 200, reply.text
    return reply.json()


def link_of(lead, monkeypatch):
    """Starts a call by email and returns it with the secret from the link the student received."""
    monkeypatch.setitem(broker.config, "TEST_RECIPIENTS", lead.email)
    MAIL.clear()
    call = start(lead, via="email")
    return call, MAIL[0][3].split("/call#")[1].split()[0]


def join(secret):
    return public.post("/api/public/join", json={"secret": secret})


def claims(token):
    return jwt.decode(token, options={"verify_signature": False})


def test_guest_link_works_once_and_only_for_its_room(lead, monkeypatch):
    call, secret = link_of(lead, monkeypatch)
    other = start(Lead(lead.browser))
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: join(secret), range(4)))
    assert sorted(r.status_code for r in replies) == [200, 410, 410, 410]
    guest, staff = claims(next(r for r in replies if r.status_code == 200).json()["token"]), claims(call["token"])
    assert guest["video"]["room"] == staff["video"]["room"] != claims(other["token"])["video"]["room"]
    assert guest["video"]["roomJoin"] and guest["video"]["canPublishData"] is False and not guest["video"].get("roomAdmin")
    assert guest["exp"] - time.time() <= 600
    everything = str(guest) + str(staff)
    assert (guest["name"], staff["name"]) == ("Student", "Counsellor") and not guest.get("metadata") and not guest.get("attributes")
    assert not any(private in everything for private in (lead.phone[-5:], lead.email, "Priya", "Channel Test", lead.id))
    assert secret not in str(lead.timeline()) and secret not in str(sql("SELECT c::text FROM crm.call_sessions c"))


def test_guest_link_fails_after_expiry_and_after_the_call(lead, monkeypatch):
    call, secret = link_of(lead, monkeypatch)
    sql("UPDATE crm.call_sessions SET expires_at = now() WHERE id = %s", call["id"])
    assert join(secret).status_code == 410
    call, secret = link_of(lead, monkeypatch)
    assert lead.browser.post(f"/api/calls/{call['id']}/end").status_code == 200
    assert join(secret).status_code == 410 and join("guess").status_code == 410
    assert claims(call["token"])["video"]["room"] in CLOSED_ROOMS
    assert lead.timeline()[0]["text"] == "Video call: the student did not join."


def test_chat_invitation_opens_only_from_that_chat_and_can_be_repeated(lead):
    call, stranger = start(lead, "call"), Lead(lead.browser)
    enter = lambda who: public.post("/api/public/chat/join", json={"token": who.token, "call_id": call["id"]}).status_code  # noqa: E731
    assert lead.chat().json()["messages"][-1]["call"] == {"id": call["id"], "kind": "call", "open": True}
    assert (enter(stranger), enter(lead), enter(lead)) == (410, 200, 410)
    assert lead.browser.post(f"/api/calls/{call['id']}/invite").status_code == 200
    assert enter(lead) == 200
    outsider = Desk("other").sign_in("rohan")
    for action in ("invite", "end"):
        assert outsider.post(f"/api/calls/{call['id']}/{action}").status_code == 403


def test_a_blocked_invitation_ends_the_call(lead):
    reply = lead.post("calls", kind="video", via="email")
    assert reply.status_code == 409 and "not a test recipient" in reply.text
    assert lead.timeline()[0]["status"] == "blocked"


def test_locking_someone_ends_their_calls(desk):
    neha, manager = Desk("n").sign_in("neha"), Desk("boss").sign_in("meera")
    lead = Lead(neha)
    sql("UPDATE crm.assignments SET user_id = (SELECT id FROM crm.users WHERE username = 'neha') WHERE student_id = %s", lead.id)
    room = claims(start(lead)["token"])["video"]["room"]
    session = next(s for s in manager.get("/api/sessions").json() if s["staff"] == "Neha Gupta")
    manager.post(f"/api/sessions/{session['id']}/lock", json={"reason": "Needs review"})
    deadline = time.monotonic() + 3
    while room not in CLOSED_ROOMS and time.monotonic() < deadline:
        time.sleep(0.05)
    manager.post(f"/api/sessions/{session['id']}/unlock", json={"reason": "All fine"})
    assert room in CLOSED_ROOMS


def test_everything_refuses_someone_elses_student(lead):
    stranger = Desk("other").sign_in("karan")
    for path, body, action in (("messages", {"channel": "sms", "text": "Hi"}, "student.message"), ("calls", {"kind": "video", "via": "email"}, "student.call"),
                               ("consent", {"channel": "sms", "granted": True}, "student.consent")):
        assert stranger.post(f"/api/students/{lead.id}/{path}", json=body).status_code == 403
        assert last_audit(action)[0] == "refused"
    assert stranger.post("/api/simulator", json={"student_id": lead.id, "channel": "sms", "text": "Hi"}).status_code == 403


# ---------- email in ----------

def test_only_a_checked_sender_joins_a_record(lead, inbox):
    inbox.append(mail_from(lead.email, "Really me"))
    messages.fetch_mail()
    assert lead.timeline()[0]["text"] == "Really me"
    inbox.append(mail_from(lead.email, "Forged", proven=False))
    messages.fetch_mail()
    assert "Forged" not in str(lead.timeline())
    assert sql("SELECT count(*) FROM crm.match_reviews WHERE %s = ANY(candidate_ids)", lead.id) == [(1,)]


def test_a_stranger_who_emails_becomes_a_lead_without_a_course(inbox):
    inbox.append(mail_from("new.person@example.com", "Tell me about fees"))
    messages.fetch_mail()
    assert sql("""SELECT s.course, s.email_masked, a.reason LIKE '%%lightest load%%' FROM crm.students s JOIN crm.assignments a ON a.student_id = s.id
                  WHERE s.id = (SELECT student_id FROM crm.communication_events WHERE content = 'Tell me about fees')""") == [("Course not chosen", "n•••@e•••.com", True)]


RAW = """From: "Asha K" <Asha@Example.com>
To: admissions@educrm.test
Message-ID: <asha@example.com>
{extra}Content-Type: {kind}

{body}"""


@pytest.mark.parametrize("extra, proven", [
    ("", False), ("Authentication-Results: mx.us; dkim=pass; dmarc=pass\n", True), ("Authentication-Results: mx.us; dmarc=fail\n", False),
    ("Authentication-Results: mx.us; dmarc=fail\nAuthentication-Results: forged; dmarc=pass\n", False)])
def test_sender_counts_as_proven_only_when_our_mail_server_says_so(extra, proven):
    item = read_email(RAW.format(extra=extra, kind="text/plain", body="Hi").encode(), "7", trusted=False)
    assert (item["proven"], item["sender"], item["name"]) == (proven, "asha@example.com", "Asha K")
    assert "asha" not in item["id"]


@pytest.mark.parametrize("kind, body, text", [
    ("text/plain", "New words\n\nOn Mon, 1 Dec 2026 at 10:00, Office wrote:\n> old words\n> more", "New words"),
    ("text/html", "<style>p{color:red}</style><p>Fees &amp; hostel?</p>", "Fees & hostel?"), ("text/plain", "", "(empty email)")])
def test_email_text(kind, body, text):
    assert read_email(RAW.format(extra="", kind=kind, body=body).encode(), "7", trusted=True)["text"] == text


def test_a_real_mailbox_is_only_searched_for_test_senders(monkeypatch):
    raw = RAW.format(extra="", kind="text/plain", body="Hi").encode()
    asked = []

    class Box:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def uid(self, command, *rest):
            asked.append((command, *rest))
            return ("OK", [b"5"]) if command == "search" else ("OK", [(b"", raw)])
    mail = Email({"SMTP_HOST": "x", "SMTP_USER": "me@x", "IMAP_HOST": "x", "TEST_RECIPIENTS": "asha@example.com"})
    monkeypatch.setattr(mail, "_imap", Box)
    mail._last_read = -100
    assert [i["sender"] for i in mail.fetch()] == ["asha@example.com"]
    assert asked == [("search", None, "UNSEEN", "FROM", '"asha@example.com"'), ("fetch", b"5", "(BODY.PEEK[])")], "nothing else is read or marked"
    assert mail.fetch() == [], "not asked again within seconds"
    mail.done(["5"])
    assert asked[-1] == ("store", "5", "+FLAGS", "(\\Seen)")
