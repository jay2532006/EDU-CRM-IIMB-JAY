"""Every way in or out of the office, behind one interface.

Email and Simulator run in the broker, which alone knows real contacts. The rest run in api.
"""

import asyncio
import email.policy
import hashlib
import hmac
import html
import imaplib
import json
import re
import smtplib
import threading
import time
import uuid
from dataclasses import dataclass
from email import message_from_bytes
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

import httpx

from .settings import MAILPIT_PORT, MAILPIT_SMTP_PORT, PUBLIC_PORT

OFFICE_ADDRESS = "admissions@educrm.test"
MAX_WEBHOOK_AGE = 300  # seconds


class Unsupported(Exception):
    pass


class BadSignature(Exception):
    pass


@dataclass(frozen=True)
class Sent:
    status: str  # sent, delivered, failed or blocked
    provider_event_id: str
    why: str = ""


class Adapter:
    name: str
    channels: tuple[str, ...]
    simulated = False

    def send(self, channel: str, to: str, text: str, subject: str = "") -> Sent:
        raise Unsupported

    def start_session(self, room: str, speaker: str) -> dict:
        raise Unsupported

    def parse_webhook(self, headers, body: bytes) -> list[dict]:
        raise Unsupported

    def health(self) -> tuple[bool, str]:
        raise Unsupported


class WebChat(Adapter):
    name, channels = "webchat", ("webchat",)

    def __init__(self, tell):
        self._tell = tell

    def send(self, channel, to, text, subject="") -> Sent:
        self._tell(to)  # The visitor's page then reads the saved message.
        return Sent("delivered", str(uuid.uuid4()))

    def health(self):
        return True, "Chat on the public page"


class WalkIn(Adapter):
    name, channels = "walkin", ("walkin",)

    def health(self):
        return True, "Front desk form"


class LiveKit(Adapter):
    name, channels = "livekit", ("call", "video")
    CHECK_EVERY = 25  # seconds

    def __init__(self, config: dict[str, str]):
        self._url, self._key, self._secret = (config.get(k, "") for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"))
        self._checked, self._accepted = float("-inf"), False

    def start_session(self, room, speaker) -> dict:
        """A short-lived token for one room. `speaker` is "Counsellor" or "Student", never a real name."""
        import datetime as dt

        from livekit import api
        token = (api.AccessToken(self._key, self._secret).with_identity(uuid.uuid4().hex).with_name(speaker).with_ttl(dt.timedelta(minutes=10))
                 # No data messages: a chat inside the call would skip redaction and the timeline.
                 .with_grants(api.VideoGrants(room_join=True, room=room, can_publish_data=False)).to_jwt())
        return {"url": self._url, "token": token}

    async def close(self, room: str) -> None:
        """Removes everyone from the room."""
        from livekit import api
        async with api.LiveKitAPI(self._url, self._key, self._secret) as client:
            await client.room.delete_room(api.DeleteRoomRequest(room=room))

    async def _ask(self) -> None:
        from livekit import api
        async with asyncio.timeout(3), api.LiveKitAPI(self._url, self._key, self._secret) as client:
            await client.room.list_rooms(api.ListRoomsRequest())

    @property
    def ready(self) -> bool:
        return bool(self._url and self._key and self._secret)

    def health(self):
        if not self.ready:
            return False, "Add the LIVEKIT_ values to .env"
        if time.monotonic() - self._checked > self.CHECK_EVERY:
            self._checked = time.monotonic()
            try:
                asyncio.run(self._ask())
                self._accepted = True
            except Exception:  # No network, a refused key or a timeout: calls would fail too.
                self._accepted = False
        return self._accepted, "Media via LiveKit Cloud" if self._accepted else "LiveKit Cloud is not answering"


class Simulator(Adapter):
    """Stands in for a WhatsApp, SMS and phone provider. It reports back through the same signed webhook a real one would use."""
    name, channels, simulated = "simulator", ("whatsapp", "sms", "call"), True

    def __init__(self, config: dict[str, str]):
        self._secret = hmac.digest(config["INTERNAL_SECRET"].encode(), b"simulator webhook", hashlib.sha256)

    def send(self, channel, to, text, subject="") -> Sent:
        sent = Sent("sent", f"sim-{uuid.uuid4()}")
        report = {"id": str(uuid.uuid4()), "type": "status", "message_id": sent.provider_event_id, "status": "delivered"}
        threading.Timer(1, self.post, [report]).start()
        return sent

    def arrive(self, channel: str, sender: str, name: str, text: str) -> None:
        self.post({"id": str(uuid.uuid4()), "type": "message", "channel": channel, "from": sender, "name": name, "text": text})

    def post(self, event: dict) -> None:
        body = json.dumps({"events": [event]}).encode()
        httpx.post(f"http://127.0.0.1:{PUBLIC_PORT}/api/public/webhooks/simulator", content=body, headers=self.sign(body), timeout=10).raise_for_status()

    def sign(self, body: bytes, at: int | None = None) -> dict[str, str]:
        stamp = str(at or int(time.time()))
        return {"X-Webhook-Timestamp": stamp, "X-Webhook-Signature": hmac.new(self._secret, stamp.encode() + b"." + body, "sha256").hexdigest()}

    def parse_webhook(self, headers, body) -> list[dict]:
        stamp = headers.get("x-webhook-timestamp", "")
        if not stamp.isascii() or not stamp.isdigit() or abs(time.time() - int(stamp)) > MAX_WEBHOOK_AGE:
            raise BadSignature
        expected = self.sign(body, int(stamp))["X-Webhook-Signature"]
        if not hmac.compare_digest(headers.get("x-webhook-signature", "").encode(), expected.encode()):
            raise BadSignature
        return json.loads(body)["events"]

    def health(self):
        return True, "Simulated. No real messages or calls"


# ---------- email ----------

class Email(Adapter):
    name, channels = "email", ("email",)
    REAL_MAILBOX_EVERY = 15  # seconds

    def __init__(self, config: dict[str, str]):
        self._config = config
        self.local = not config.get("SMTP_HOST")  # Mailpit: nothing leaves this PC.
        self.provider = "mailpit" if self.local else "mailbox"
        self._api = httpx.Client(base_url=f"http://127.0.0.1:{MAILPIT_PORT}/api/v1", auth=("broker", config.get("MAILPIT_PASSWORD", "")), timeout=5)
        self._last_read = 0.0

    @property
    def recipients(self) -> set[str]:
        return {a.strip().lower() for a in self._config.get("TEST_RECIPIENTS", "").split(",") if a.strip()}

    @property
    def address(self) -> str:
        return OFFICE_ADDRESS if self.local else self._config["SMTP_USER"]

    def send(self, channel, to, text, subject="") -> Sent:
        event_id = str(uuid.uuid4())
        if to.lower() not in self.recipients:
            return Sent("blocked", event_id, "Blocked: not a test recipient")
        try:
            self._deliver(self.address, to, subject, text)
        except (OSError, smtplib.SMTPException) as error:
            return Sent("failed", event_id, f"The mail server refused it ({type(error).__name__}).")
        return Sent("delivered" if self.local else "sent", event_id)

    def _deliver(self, sender: str, to: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"], message["Message-ID"] = sender, to, subject, make_msgid(domain="educrm.test")
        message.set_content(text)
        if self.local:
            with smtplib.SMTP("127.0.0.1", MAILPIT_SMTP_PORT, timeout=10) as server:
                server.send_message(message)
            return
        with smtplib.SMTP(self._config["SMTP_HOST"], int(self._config.get("SMTP_PORT") or 587), timeout=10) as server:
            server.starttls()
            server.login(self._config["SMTP_USER"], self._config["SMTP_PASSWORD"])
            server.send_message(message)

    def arrive(self, sender: str, name: str, text: str) -> None:
        """For the simulator page: a real email from the student, over SMTP, into the local test mailbox."""
        if not self.local:
            raise Unsupported
        self._deliver(f'"{name}" <{sender}>', self.address, "Question about admission", text)

    def fetch(self) -> list[dict]:
        """Unread emails, as {handle, id, sender, name, text, proven}."""
        if self.local:
            found = self._api.get("/search", params={"query": f"is:unread to:{self.address}", "limit": 20}).raise_for_status().json()["messages"]
            return [read_email(self._api.get(f"/message/{m['ID']}/raw").raise_for_status().content, m["ID"], trusted=True) for m in found]
        if not self._config.get("IMAP_HOST") or time.monotonic() - self._last_read < self.REAL_MAILBOX_EVERY:
            return []
        self._last_read = time.monotonic()
        items = []
        with self._imap() as box:
            # Asks only for test senders, so the owner's other mail is never opened or marked as read.
            for address in sorted(self.recipients):
                for uid in box.uid("search", None, "UNSEEN", "FROM", f'"{address}"')[1][0].split()[:20]:
                    raw = box.uid("fetch", uid, "(BODY.PEEK[])")[1][0][1]
                    item = read_email(raw, uid.decode(), trusted=False)
                    if item["sender"] == address:
                        items.append(item)
        return items

    def done(self, handles: list[str]) -> None:
        if self.local:
            self._api.put("/messages", json={"IDs": handles, "Read": True}).raise_for_status()
            return
        with self._imap() as box:
            for uid in handles:
                box.uid("store", uid, "+FLAGS", "(\\Seen)")

    def _imap(self) -> imaplib.IMAP4_SSL:
        box = imaplib.IMAP4_SSL(self._config["IMAP_HOST"], timeout=10)
        box.login(self._config["IMAP_USER"], self._config["IMAP_PASSWORD"])
        box.select("INBOX")
        return box

    def health(self):
        try:
            if self.local:
                self._api.get("/info").raise_for_status()
                return True, "Local test mailbox"
            with smtplib.SMTP(self._config["SMTP_HOST"], int(self._config.get("SMTP_PORT") or 587), timeout=5) as server:
                return server.noop()[0] == 250, "Real mailbox, test recipients only"
        except (OSError, httpx.HTTPError, smtplib.SMTPException):
            return False, "The mail server is not answering"


QUOTED = re.compile(r"(?m)^(?:On .{5,200}wrote:|-{2,} ?Original Message ?-{2,}|>).*", re.S)


def read_email(raw: bytes, handle: str, trusted: bool) -> dict:
    message = message_from_bytes(raw, policy=email.policy.default)
    name, sender = parseaddr(str(message.get("From", "")))
    body = message.get_body(("plain", "html"))
    text = body.get_content() if body else ""
    if body and body.get_content_type() == "text/html":
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", text)))
    # "From" is easy to forge. Only the top header, written by our own mail server, says whether it checked out.
    checked = str(next(iter(message.get_all("Authentication-Results", [])), ""))
    return {"handle": handle, "sender": sender.lower(), "name": name or "Email enquiry", "proven": trusted or bool(re.search(r"\bdmarc=pass\b", checked)),
            # A Message-ID can contain an address, so only its hash is kept.
            "id": hashlib.sha256((str(message.get("Message-ID", "")) or handle).encode()).hexdigest()[:32],
            "text": QUOTED.sub("", text).strip()[:4000] or "(empty email)"}
