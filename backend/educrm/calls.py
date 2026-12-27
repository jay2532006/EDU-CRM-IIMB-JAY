"""Voice and video. One flow: a voice call is a video call with the camera off."""

import asyncio
import datetime as dt
import logging
import secrets
import threading
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import core, recovery
from .adapters import LiveKit
from .core import Who, get_student, signed_in, token_hash
from .messages import CHANNEL_NAME, deliver, open_chat, why_not
from .models import CallSession, ChatSession, Communication, now
from .settings import LOCAL

router = APIRouter()
livekit = LiveKit(core.config)
LINK_MINUTES = 15
GONE = "This invitation has already been used or has ended. Ask your counsellor for a new one."


class NewCall(BaseModel):
    kind: Literal["call", "video"]
    via: Literal["webchat", "email"]  # Only ways that really reach the student. A simulated link would lead nowhere.


def public_url() -> str:
    path = LOCAL / "public-url.txt"
    if not path.exists():
        raise HTTPException(503, "The public page is not running, so no link can be sent.")
    return path.read_text("utf-8").strip()


@router.post("/api/students/{student_id}/calls")
def start_call(student_id: str, body: NewCall, who: Who = Depends(signed_in)) -> dict:
    if not livekit.ready:  # Not health(): the call must not wait for a check.
        raise HTTPException(503, "Calls are not set up. Add the LIVEKIT_ values to .env.")
    with Session(core.engine) as db:
        student = get_student(db, who, student_id, "student.call")
        for channel in {body.kind, body.via}:
            if why := why_not(db, student, channel):
                who.log("student.call", "refused", why, student.id)
                raise HTTPException(409, why)
        chat = open_chat(db, student.id) if body.via == "webchat" else None
        call = CallSession(student_id=student.id, user_id=who.user.id, kind=body.kind, room=uuid.uuid4().hex)
        call.id, event_id = uuid.uuid4(), uuid.uuid4()
        event = Communication(id=event_id, student_id=student.id, channel=body.kind, direction="outbound", type="session", status="invited",
                              content=f"Invited to a {noun(body.kind)} by {CHANNEL_NAME[body.via]}.", provider="livekit",
                              provider_event_id=str(call.id), user_id=who.user.id, chat_id=chat and chat.id)
        db.add(event)
        db.flush()
        call.event_id = event_id
        secret = invite(call)
        db.add(call)
        who.log("student.call", "allowed", f"Started a {noun(body.kind)}.", student.id)
        db.commit()
        # The link works once, so it is never stored: the timeline only says that it was sent.
        sent = deliver(student, body.via, f"Your counsellor invites you to a {noun(body.kind)}. Open {public_url()}/call#{secret} within {LINK_MINUTES} minutes. "
                       "The link works once.", chat) if body.via != "webchat" else None
        if sent and sent["status"] in ("blocked", "failed"):
            event.status, event.content, call.ended_at = sent["status"], f"Invitation to a {noun(body.kind)} not sent. {sent['why']}", now()
        db.commit()
        core.lead_changed(db, student.id)
        if call.ended_at:
            raise HTTPException(409, sent["why"])
        if chat:
            core.live.to_visitor(chat.id)
        return {"id": str(call.id), "kind": call.kind, "student": str(student.id)} | livekit.start_session(call.room, "Counsellor")


def noun(kind: str) -> str:
    return "video call" if kind == "video" else "voice call"


def invite(call: CallSession) -> str:
    """A fresh single-use secret for the guest. Only its hash is kept."""
    secret = secrets.token_urlsafe(24)
    call.link_hash, call.used_at, call.expires_at = token_hash(secret), None, now() + dt.timedelta(minutes=LINK_MINUTES)
    return secret


def own_call(db: Session, who: Who, call_id: uuid.UUID) -> CallSession:
    call = db.scalar(select(CallSession).where(CallSession.id == call_id, CallSession.user_id == who.user.id).with_for_update())
    if not call:
        who.log("call", "refused", "Not this person's call.")
        raise HTTPException(403, "This call isn't yours.")
    return call


@router.post("/api/calls/{call_id}/invite")
def invite_again(call_id: uuid.UUID, who: Who = Depends(signed_in)) -> dict:
    """Lets the student in once more, for example after closing the page by mistake."""
    with Session(core.engine) as db:
        call = own_call(db, who, call_id)
        student = get_student(db, who, str(call.student_id), "student.call")
        if call.ended_at:
            raise HTTPException(409, "This call has ended.")
        event = db.get(Communication, call.event_id)
        if not event.chat_id:
            raise HTTPException(409, "Only a chat invitation can be opened again. End this call and start a new one.")
        invite(call)
        who.log("student.call", "allowed", "Invited again.", student.id)
        db.commit()
        core.live.to_visitor(event.chat_id)
    return {"ok": True}


@router.post("/api/calls/{call_id}/end")
def end_call(call_id: uuid.UUID, who: Who = Depends(signed_in)) -> dict:
    with Session(core.engine) as db:
        call = own_call(db, who, call_id)
        finish(db, call)
        who.log("student.call", "allowed", "Ended the call.", call.student_id)
        db.commit()
        core.lead_changed(db, call.student_id)
    return {"ok": True}


def finish(db: Session, call: CallSession) -> None:
    if call.ended_at:
        return
    call.ended_at = now()
    event = db.get(Communication, call.event_id)
    if call.joined_at:
        minutes = max(1, round((call.ended_at - call.joined_at).total_seconds() / 60))
        event.status, event.content = "completed", f"{noun(call.kind).capitalize()}, {minutes} minute{'s' if minutes > 1 else ''}."
    else:
        event.status, event.content = "missed", f"{noun(call.kind).capitalize()}: the student did not join."
    threading.Thread(target=close_room, args=(call.room,), daemon=True).start()
    if event.chat_id:
        core.live.to_visitor(event.chat_id)


def close_room(room: str) -> None:
    try:
        asyncio.run(livekit.close(room))
    except Exception as error:  # Usually "no such room": nobody ever joined it.
        logging.getLogger("calls").info("Room not closed: %s", type(error).__name__)


def end_calls_of(user_ids) -> None:
    """A locked or revoked person must not stay in a call with a student."""
    with Session(core.engine) as db:
        for call in db.scalars(select(CallSession).where(CallSession.user_id.in_(user_ids), CallSession.ended_at.is_(None))).all():
            finish(db, call)
        db.commit()


# ---------- the student's side ----------

def admit(condition) -> dict:
    """Lets a guest in once. One statement, so two taps at the same moment cannot both succeed."""
    with Session(core.engine) as db:
        call = db.scalar(update(CallSession).where(condition, CallSession.used_at.is_(None), CallSession.ended_at.is_(None), CallSession.expires_at > now())
                         .values(used_at=now(), joined_at=now()).returning(CallSession))
        if not call:
            raise HTTPException(410, GONE)
        recovery.reached(db, call.student_id, call.user_id, recovery.score(db, call.student_id))
        db.get(Communication, call.event_id).status = "joined"
        core.audit.write("call.join", "allowed", f"The student joined a {noun(call.kind)}.", ip="outside", student_id=call.student_id)
        db.commit()
        core.lead_changed(db, call.student_id)
        return {"kind": call.kind} | livekit.start_session(call.room, "Student")


class Link(BaseModel):
    secret: str


@router.post("/api/public/join")
def join_by_link(body: Link) -> dict:
    return admit(CallSession.link_hash == token_hash(body.secret))


class ChatJoin(BaseModel):
    token: str
    call_id: uuid.UUID


@router.post("/api/public/chat/join")
def join_from_chat(body: ChatJoin) -> dict:
    mine = (select(Communication.id).join(ChatSession, ChatSession.id == Communication.chat_id)
            .where(ChatSession.token_hash == token_hash(body.token), ChatSession.expires_at > now()))
    return admit((CallSession.id == body.call_id) & CallSession.event_id.in_(mine))
