"""The vault process: the only one given the vault key and the vault database password."""

import hmac
import uuid
from typing import Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel

from . import redact, safe_errors, settings
from .adapters import Email, Simulator, Unsupported
from .models import make_engine
from .vault import InvalidContact, Vault, normalise

config = settings.load("broker")
engine = make_engine("educrm_broker", config["VAULT_DB_PASSWORD"])
vault = Vault(config)
mail, simulator = Email(config), Simulator(config)
senders: dict[str, str] = {}  # Addresses of emails handed to api, which only ever holds the reference.


def require_internal(request: Request) -> None:
    given = request.headers.get("x-internal-secret", "")
    if not hmac.compare_digest(given.encode(), config["INTERNAL_SECRET"].encode()):
        raise HTTPException(403, "Refused")


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(require_internal)])
safe_errors.install(app)


class NewContact(BaseModel):
    student_id: uuid.UUID
    kind: Literal["phone", "email"]
    value: str
    verified: bool = False


@app.post("/contacts")
def store_contact(contact: NewContact) -> dict:
    try:
        with engine.begin() as db:
            return {"masked": vault.store(db, contact.student_id, contact.kind, contact.value, contact.verified)}
    except InvalidContact as error:
        raise HTTPException(422, str(error)) from None


class Incoming(BaseModel):
    kind: Literal["phone", "email"]
    value: str = ""
    ref: str = ""  # Instead of a value: an email this process fetched.
    proven: bool = False  # The channel itself proved it, such as the sender of a received email.
    found: bool = False  # Picked out of free text, so skip it if it turns out not to be a contact.


class Intake(BaseModel):
    student_id: uuid.UUID  # A new id, used unless a proven contact belongs to exactly one student.
    contacts: list[Incoming]


@app.post("/intake")
def intake(body: Intake) -> dict:
    """Stores the contacts and decides whose they are, in one transaction."""
    usable = []
    for contact in body.contacts:
        try:
            usable.append((contact.kind, normalise(contact.kind, senders.get(contact.ref, "") if contact.ref else contact.value), contact.proven))
        except InvalidContact as error:
            if not contact.found:
                raise HTTPException(422, str(error)) from None
    masks, others, proven = {}, set(), set()
    with engine.begin() as db:
        # Always the same order. Storing locks the contact, so two enquiries at once cannot miss each other.
        for kind, value, is_proven in sorted(usable):
            masks[kind, value] = vault.store(db, body.student_id, kind, value, is_proven)
            holders = vault.holders(db, kind, value) - {body.student_id}
            others |= holders
            if is_proven:
                proven |= holders
        owner = body.student_id
        if len(proven) == 1:
            (owner,) = proven
            vault.move(db, body.student_id, owner)
    first = {kind: masks[kind, value] for kind, value, _ in reversed(usable)}
    return {"student_id": owner, "attached": owner != body.student_id, "phone": first.get("phone"), "email": first.get("email"),
            "others": [] if owner != body.student_id else sorted(others)}


# ---------- channels that need a real contact ----------

class Outgoing(BaseModel):
    student_id: uuid.UUID
    channel: Literal["email", "whatsapp", "sms"]
    text: str
    subject: str


def contact_for(student_id: uuid.UUID, channel: str) -> str:
    with engine.begin() as db:
        contact = vault.contact_of(db, student_id, "email" if channel == "email" else "phone")
    if not contact:
        raise HTTPException(422, "There is no contact for that channel.")
    return contact


@app.post("/send")
def send(body: Outgoing) -> dict:
    adapter = mail if body.channel == "email" else simulator
    sent = adapter.send(body.channel, contact_for(body.student_id, body.channel), body.text, body.subject)
    return {"status": sent.status, "why": sent.why, "provider": mail.provider if adapter is mail else adapter.name, "provider_event_id": sent.provider_event_id}


class Pretend(BaseModel):
    student_id: uuid.UUID
    channel: Literal["email", "whatsapp", "sms", "call"]
    text: str
    name: str


@app.post("/simulate")
def simulate(body: Pretend) -> dict:
    contact = contact_for(body.student_id, body.channel)
    try:
        if body.channel == "email":
            mail.arrive(contact, body.name, body.text)
        else:
            simulator.arrive(body.channel, contact, body.name, body.text)
    except Unsupported:
        raise HTTPException(422, "A real mailbox is connected. Send a real email to it instead.") from None
    return {"ok": True}


@app.post("/mail")
def fetch_mail() -> dict:
    """Unread emails without their senders' addresses."""
    items = []
    for item in mail.fetch():
        ref = str(uuid.uuid4())
        senders[ref] = item.pop("sender")
        items.append(item | {"ref": ref, "provider": mail.provider, "name": redact.redact(item["name"])[0]})
    return {"items": items}


class Done(BaseModel):
    handles: list[str]


@app.post("/mail/done")
def mail_done(body: Done) -> dict:
    mail.done(body.handles)
    senders.clear()
    return {"ok": True}


@app.post("/channels")
def channels() -> dict:
    return {"channels": [{"adapter": a.name, "channels": a.channels, "simulated": a.simulated, "ok": ok, "note": note}
                         for a in (mail, simulator) for ok, note in [a.health()]]}


class Merge(BaseModel):
    source: uuid.UUID
    target: uuid.UUID


@app.post("/merge")
def merge(body: Merge) -> dict:
    with engine.begin() as db:
        vault.move(db, body.source, body.target)
    return {"ok": True}


@app.get("/health")
def health() -> dict:
    return {"ok": True}


if __name__ == "__main__":
    redact.set_up_logging()
    uvicorn.run(app, host="127.0.0.1", port=settings.BROKER_PORT, access_log=False, proxy_headers=False,
                server_header=False, log_config=None)
