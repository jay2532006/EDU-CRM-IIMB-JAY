"""Talking to students on any channel: staff replies, the student's web chat, webhooks, email, walk-ins and consent."""

import asyncio
import logging
import threading
import time
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import core, intake, recovery
from .adapters import BadSignature, Simulator, WalkIn, WebChat
from .core import Who, get_student, signed_in, token_hash
from .intake import Arrival, Course, Language, receive
from .models import CallSession, ChatSession, Communication, Consent, Student, User, now
from .redact import redact

router = APIRouter()
CHANNEL_NAME = {"webchat": "web chat", "whatsapp": "WhatsApp", "sms": "SMS", "email": "email", "call": "phone or voice call", "video": "video call"}
Via = Literal["webchat", "whatsapp", "sms", "email"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
simulator = Simulator(core.config)
webchat = WebChat(core.live.to_visitor)


# ---------- consent ----------

def may_contact(db: Session, student: Student, channel: str) -> str | None:
    """The reason why not, or None. Web chat and video are opened by the student, so they need no tick, but both can be withdrawn."""
    first = student.name.split()[0]
    newest = db.scalar(select(Consent).where(Consent.student_id == student.id, Consent.channel == channel).order_by(Consent.at.desc()).limit(1))
    if newest is None and channel not in ("webchat", "video"):
        return f"{first} has not agreed to contact by {CHANNEL_NAME[channel]}."
    if newest is not None and not newest.granted:
        return f"{first} has not agreed to contact by {CHANNEL_NAME[channel]}, or has withdrawn it."
    if student.is_minor and not student.guardian_consent:
        return f"{first} is under 18 and no guardian has agreed."
    return None


def why_not(db: Session, student: Student, channel: str) -> str | None:
    """The reason this channel cannot be used right now, or None. The screen shows it and every send checks it again."""
    if why := may_contact(db, student, channel):
        return why
    if channel == "webchat" and not open_chat(db, student.id):
        return "This student has no open web chat."
    if channel == "email" and not student.email_masked:
        return "There is no email address for this student."
    if channel in ("whatsapp", "sms") and not student.phone_masked:
        return "There is no phone number for this student."
    return None


class ConsentIn(BaseModel):
    channel: Literal["webchat", "whatsapp", "sms", "email", "call", "video"]
    granted: bool


@router.post("/api/students/{student_id}/consent")
def record_consent(student_id: str, body: ConsentIn, who: Who = Depends(signed_in)) -> dict:
    with Session(core.engine) as db:
        student = get_student(db, who, student_id, "student.consent")
        db.add(Consent(student_id=student.id, channel=body.channel, granted=body.granted, source=f"recorded by {who.user.name}"))
        who.log("student.consent", "allowed", f"{CHANNEL_NAME[body.channel]}: {'agreed' if body.granted else 'withdrawn'}.", student.id)
        db.commit()
        core.lead_changed(db, student.id)
    return {"ok": True}


# ---------- staff to student ----------

def open_chat(db: Session, student_id: uuid.UUID) -> ChatSession | None:
    return db.scalar(select(ChatSession).where(ChatSession.student_id == student_id, ChatSession.expires_at > now())
                     .order_by(ChatSession.created_at.desc()).limit(1))


def deliver(student: Student, channel: str, text: str, chat: ChatSession | None) -> dict:
    """Hands a message to the right adapter. Real contacts are looked up inside the broker, never here."""
    if channel == "webchat":
        sent = webchat.send(channel, chat.id, text)
        return {"status": sent.status, "provider": "web-chat", "provider_event_id": sent.provider_event_id, "why": sent.why}
    return core.vault_call("/send", {"student_id": str(student.id), "channel": channel, "text": text, "subject": f"Your enquiry about {student.course}"})


class Message(BaseModel):
    channel: Via
    text: Text


@router.post("/api/students/{student_id}/messages")
def send_message(student_id: str, body: Message, who: Who = Depends(signed_in)) -> dict:
    text, found = redact(body.text)  # What is sent is what is stored, so staff cannot pass on a private number either.
    with Session(core.engine) as db:
        student = get_student(db, who, student_id, "student.message")
        if why := why_not(db, student, body.channel):
            who.log("student.message", "refused", why, student.id)
            raise HTTPException(409, why)
        chat = open_chat(db, student.id) if body.channel == "webchat" else None
        simulated = body.channel in simulator.channels
        before = recovery.score(db, student.id)
        # Saved before it is sent, so a message can never go out without a trace.
        event = Communication(student_id=student.id, channel=body.channel, direction="outbound", type="message", content=text, provider="sending",
                              provider_event_id=str(uuid.uuid4()), status="sending", is_simulated=simulated, user_id=who.user.id, chat_id=chat and chat.id)
        db.add(event)
        who.log("student.message", "allowed", f"Message by {CHANNEL_NAME[body.channel]}.", student.id)
        db.commit()
        try:
            sent = deliver(student, body.channel, text, chat)
        except HTTPException:
            event.status = "failed"
            db.commit()
            core.lead_changed(db, student.id)
            raise
        event.status, event.provider, event.provider_event_id = sent["status"], sent["provider"], sent["provider_event_id"]
        if event.status in recovery.REACHED:
            recovery.reached(db, student.id, who.user.id, before)
        db.commit()
        core.lead_changed(db, student.id)
    return {"status": sent["status"], "why": sent["why"], "contacts_hidden": len(found)}


@router.get("/api/channels")
def channels(who: Who = Depends(signed_in)) -> list[dict]:
    from .calls import livekit
    here = [{"adapter": a.name, "channels": a.channels, "simulated": a.simulated, "ok": ok, "note": note}
            for a in (webchat, livekit, WalkIn()) for ok, note in [a.health()]]
    try:
        return here + core.vault_call("/channels", {})["channels"]
    except HTTPException:
        return here + [{"adapter": "broker", "channels": ["email", "whatsapp", "sms"], "simulated": False, "ok": False, "note": "The contact vault is not answering"}]


# ---------- student to staff: web chat ----------

class ChatIn(BaseModel):
    token: str
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    key: uuid.UUID | None = None  # Made by the page, so sending again after a lost connection stores one message.


def find_chat(db: Session, token: str) -> ChatSession:
    chat = db.scalar(select(ChatSession).where(ChatSession.token_hash == token_hash(token), ChatSession.expires_at > now()))
    if not chat:
        raise HTTPException(404, "This chat has ended. Send a new enquiry.")
    return chat


@router.post("/api/public/chat")
def chat(body: ChatIn) -> dict:
    """Saves a message, if there is one, and returns this visitor's chat. Nothing else from the record is ever included."""
    with Session(core.engine) as db:
        mine = find_chat(db, body.token)
        if body.text:
            say_in_chat(db, mine, body.text, body.key or uuid.uuid4())
        rows = db.execute(select(Communication, User.name, CallSession).outerjoin(User, User.id == Communication.user_id)
                          .outerjoin(CallSession, CallSession.event_id == Communication.id)
                          .where(Communication.chat_id == mine.id, Communication.status.not_in(("sending", "failed", "blocked")))
                          .order_by(Communication.at.desc()).limit(100)).all()
    return {"messages": [{"id": str(m.id), "at": m.at.isoformat(), "from": name.split()[0] if name else None, "text": m.content,
                          "call": call and {"id": str(call.id), "kind": call.kind, "open": not call.used_at and not call.ended_at and call.expires_at > now()}}
                         for m, name, call in reversed(rows)]}


def say_in_chat(db: Session, chat: ChatSession, text: str, key: uuid.UUID) -> None:
    if db.scalar(select(Communication.id).where(Communication.provider == "web-chat", Communication.provider_event_id == str(key))):
        return
    student = db.get(Student, chat.student_id)
    text, found = redact(text)
    intake.keep_found_contacts(student, found)
    db.add(Communication(student_id=student.id, channel="webchat", direction="inbound", type="message", content=text, provider="web-chat",
                         provider_event_id=str(key), status="received", chat_id=chat.id))
    try:
        db.commit()
    except IntegrityError:  # The same message twice at the same moment.
        return db.rollback()
    core.lead_changed(db, student.id, inbound=True)


@router.websocket("/api/public/chat/live")
async def chat_live(socket: WebSocket) -> None:
    """Only says "read again". The token comes in the first message, because addresses end up in logs."""

    def look_up(token: str) -> uuid.UUID:
        with Session(core.engine) as db:
            return find_chat(db, token).id

    await socket.accept()
    try:
        async with asyncio.timeout(10):
            token = await socket.receive_text()
        chat_id = await asyncio.to_thread(look_up, token)
        core.live.loop = asyncio.get_running_loop()
        core.live.visitors[socket] = chat_id
        await socket.send_json({"type": "ready"})
        while True:
            await socket.receive_text()
    except (HTTPException, TimeoutError):
        await socket.close(4404)
    except WebSocketDisconnect:
        pass
    finally:
        core.live.visitors.pop(socket, None)


# ---------- providers ----------

@router.post("/api/public/webhooks/simulator")
async def webhook(request: Request) -> dict:
    body = await request.body()
    try:
        events = simulator.parse_webhook(request.headers, body)
    except BadSignature:
        await asyncio.to_thread(core.audit.write, "webhook", "refused", "Bad or old signature.", ip="outside")
        raise HTTPException(401, "Refused") from None
    for event in events:
        await asyncio.to_thread(take_event, event)
    return {"ok": True}


def take_event(event: dict) -> None:
    if event["type"] == "status":
        with Session(core.engine) as db:
            sent = db.scalar(select(Communication).where(Communication.provider == simulator.name, Communication.provider_event_id == event["message_id"]))
            if sent and event["status"] in ("delivered", "failed"):
                sent.status = event["status"]
                db.commit()
                core.lead_changed(db, sent.student_id)
        return
    receive(Arrival(channel=event["channel"], type="message", provider=simulator.name, provider_event_id=event["id"], text=event["text"], name=event["name"],
                    source=CHANNEL_NAME[event["channel"]], contacts=[{"kind": "phone", "value": event["from"], "proven": True}], is_simulated=True))


class Simulated(BaseModel):
    student_id: str
    channel: Literal["whatsapp", "sms", "call", "email"]
    text: Text


@router.post("/api/simulator")
def simulate(body: Simulated, who: Who = Depends(signed_in)) -> dict:
    """The presenter's page. The broker plays the provider, so the message comes back in through the front door."""
    with Session(core.engine) as db:
        student = get_student(db, who, body.student_id, "simulator")
        if not (student.email_masked if body.channel == "email" else student.phone_masked):
            raise HTTPException(409, f"There is no {'email address' if body.channel == 'email' else 'phone number'} for this student.")
        who.log("simulator", "allowed", f"Simulated {CHANNEL_NAME[body.channel]} from the student.", student.id)
        core.vault_call("/simulate", {"student_id": str(student.id), "channel": body.channel, "text": body.text, "name": student.name})
    if body.channel == "email":
        fetch_mail()
    return {"ok": True}


reading = threading.Lock()  # The background reader and the simulator page take turns.


def fetch_mail() -> None:
    """Brings unread emails in. The broker keeps each sender's address and hands over only a reference to it."""
    with reading:
        read_mail()


def read_mail() -> None:
    items = core.vault_call("/mail", {})["items"]
    for item in items:
        receive(Arrival(channel="email", type="message", provider=item["provider"], provider_event_id=item["id"], text=item["text"], name=item["name"],
                        source="email", contacts=[{"kind": "email", "ref": item["ref"], "proven": item["proven"]}]))
    if items:
        core.vault_call("/mail/done", {"handles": [i["handle"] for i in items]})


def watch_mail() -> None:
    """Runs for as long as api does."""
    while True:
        try:
            fetch_mail()
        except Exception as error:
            logging.getLogger("mail").warning("Mail not read: %s", type(error).__name__)
            time.sleep(20)
        time.sleep(3)


# ---------- walk-ins ----------

class Visitor(BaseModel):
    key: uuid.UUID
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    course: Course
    language: Language
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    message: Text
    consent: list[Literal["call", "whatsapp", "sms", "email"]] = Field(max_length=4)
    is_minor: bool
    guardian_consent: bool = False


@router.post("/api/walkins")
def walk_in(body: Visitor, who: Who = Depends(signed_in)) -> dict:
    student_id = receive(intake.from_form(body, channel="walkin", type="visit", provider="front-desk", source="the front desk"))
    if not student_id:
        return {"counsellor": None, "again": True}
    who.log("walkin", "allowed", "Walk-in added.", student_id)
    with Session(core.engine) as db:
        owner = core.owner_of(db, student_id)
    return {"counsellor": owner and owner.name, "again": False}
