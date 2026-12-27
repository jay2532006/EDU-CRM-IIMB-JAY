"""Everything that arrives from outside: whose it is, what gets stored, and who takes the lead."""

import datetime as dt
import hashlib
import hmac
import uuid
from dataclasses import dataclass, field
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import core
from .models import (CLOSED, COURSES, LANGUAGES, Assignment, ChatSession, Communication, Consent, Lead, MatchReview, PipelineEvent,
                     Student, User, now)
from .redact import redact

router = APIRouter()
INTAKE_LOCK = 72160002
NO_COURSE = "Course not chosen"
VISITOR_DAYS = 2


# ---------- allocation ----------

@dataclass(frozen=True)
class Counsellor:
    id: uuid.UUID
    name: str
    courses: list[str]
    languages: list[str]
    capacity: int
    load: int
    online: bool = False


def choose(people: list[Counsellor], course: str, language: str) -> tuple[Counsellor, str] | None:
    """Filter by course and capacity, then 0.40 workload + 0.30 course + 0.20 availability + 0.10 language."""
    known = course != NO_COURSE  # An email or a message can arrive before any course is chosen.
    fit = [p for p in people if (course in p.courses or not known) and p.load < p.capacity]
    if not fit:
        return None

    def score(p: Counsellor) -> float:
        return (0.40 * (1 - p.load / p.capacity) + 0.30 * (1 if p.courses[0] == course or not known else 0.5)
                + 0.20 * p.online + 0.10 * (language in p.languages))

    best = max(fit, key=lambda p: (score(p), p.name))
    lightest = best.load / best.capacity == min(p.load / p.capacity for p in fit)
    why = [f"{'lightest load' if lightest else 'has room'} ({best.load} of {best.capacity})"]
    if known:
        why.append(f"{'mainly handles' if best.courses[0] == course else 'handles'} {course}")
    if language in best.languages:
        why.append(f"speaks {language}")
    if best.online:
        why.append("signed in now")
    return best, f"{best.name.split()[0]}: {', '.join(why)}"


def allocate(db: Session, student: Student, people=None, by: uuid.UUID | None = None) -> User | None:
    """Gives an unassigned student to the best counsellor on shift. `people` narrows who may be chosen."""
    people = select(User).where(User.role == "counsellor", User.active) if people is None else people
    loads = dict(db.execute(select(Assignment.user_id, func.count()).join(Lead, Lead.student_id == Assignment.student_id)
                            .where(Assignment.ended_at.is_(None), Lead.stage.not_in(CLOSED)).group_by(Assignment.user_id)).all())
    online = {s.user_id for s in list(core.live.sockets.values())}
    staff = {u.id: u for u in db.scalars(people.where(User.on_shift))}
    chosen = choose([Counsellor(u.id, u.name, u.courses, u.languages, u.capacity, loads.get(u.id, 0), u.id in online)
                     for u in staff.values()], student.course, student.language)
    if not chosen:
        return None
    best, reason = chosen
    db.add(Assignment(student_id=student.id, user_id=best.id, assigned_by=by, reason=reason))
    db.flush()
    return staff[best.id]


# ---------- arrivals ----------

@dataclass
class Arrival:
    channel: str
    type: str
    provider: str
    provider_event_id: str
    text: str
    name: str
    source: str
    course: str = NO_COURSE
    language: str = "English"
    contacts: list[dict] = field(default_factory=list)  # kind, value or ref, and proven when the channel itself proves it
    consent: dict[str, bool] = field(default_factory=dict)
    is_minor: bool = False
    guardian_consent: bool = False
    is_simulated: bool = False
    chat_token: str = ""  # Opens a web chat for this visitor.


def receive(item: Arrival) -> uuid.UUID | None:
    """Stores one arrival and returns its student, or None if this exact item was already stored."""
    text, in_text = redact(item.text)
    name, in_name = redact(item.name)
    contacts = item.contacts + [{"kind": k, "value": v, "found": True} for k, v in in_text + in_name]
    with Session(core.engine, expire_on_commit=False) as db:
        # shortcut: one arrival at a time, so two at once cannot miss each other or pick the same counsellor.
        # Lock per contact instead if arrivals ever queue up.
        db.execute(select(func.pg_advisory_xact_lock(INTAKE_LOCK)))
        if db.scalar(select(Communication.id).where(Communication.provider == item.provider,
                                                    Communication.provider_event_id == item.provider_event_id)):
            return None
        reply = core.vault_call("/intake", {"student_id": str(uuid.uuid4()), "contacts": contacts})
        student_id = uuid.UUID(reply["student_id"])
        student = db.get(Student, student_id)
        is_new = student is None
        if is_new:
            student = Student(id=student_id, name=name, course=item.course, language=item.language, is_minor=item.is_minor,
                              guardian_consent=item.guardian_consent, is_provisional=not any(c.get("proven") for c in contacts),
                              delete_after=now() + dt.timedelta(days=VISITOR_DAYS))
            db.add(student)
            db.flush()
            lead = Lead(student_id=student.id, source=item.source)
            db.add(lead)
            db.flush()
            db.add(PipelineEvent(lead_id=lead.id, to_stage="New"))
        else:
            student.is_provisional = False
        student.phone_masked = student.phone_masked or reply["phone"]
        student.email_masked = student.email_masked or reply["email"]
        chat = None
        if item.chat_token:
            chat = ChatSession(student_id=student.id, token_hash=core.token_hash(item.chat_token), expires_at=now() + dt.timedelta(days=VISITOR_DAYS))
            db.add(chat)
            db.flush()
        db.add(Communication(student_id=student.id, chat_id=chat and chat.id, channel=item.channel, direction="inbound", type=item.type, content=text,
                             provider=item.provider, provider_event_id=item.provider_event_id, status="received",
                             is_simulated=item.is_simulated))
        db.add_all(Consent(student_id=student.id, channel=c, granted=g, source=item.source) for c, g in item.consent.items())
        known = db.scalars(select(Student.id).where(Student.id.in_([uuid.UUID(i) for i in reply["others"]]))).all()
        if known:
            db.add(MatchReview(student_id=student.id, candidate_ids=list(known)))
        db.flush()
        if not core.owner_of(db, student.id):
            allocate(db, student)
        core.audit.write("arrival", "allowed", f"{'New lead' if is_new else 'Added to a known student'} from {item.source}.",
                         ip="outside", student_id=student.id, details={"needs_review": bool(known)})
        db.commit()
        core.lead_changed(db, student.id, new=is_new, inbound=True)
    return student.id


def keep_found_contacts(student: Student, found: list[tuple[str, str]]) -> None:
    """Contacts spotted in a text go to the vault. The student gets the masked form if there was none."""
    for kind, value in found:
        try:
            reply = core.vault_call("/contacts", {"student_id": str(student.id), "kind": kind, "value": value})
        except HTTPException as error:
            if error.status_code != 422:  # 422: it looked like a contact and was not one. It stays hidden.
                raise
            continue
        column = f"{kind}_masked"
        setattr(student, column, getattr(student, column) or reply["masked"])


# ---------- the public enquiry form ----------

Course = Literal[COURSES]
Language = Literal[LANGUAGES]


OUTREACH = ("call", "whatsapp", "sms", "email")  # Web chat and video are opened by the student, so they need no tick.


class Enquiry(BaseModel):
    key: uuid.UUID  # Made by the form, so a double tap or a retry is stored once.
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    course: Course
    language: Language
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    consent: list[Literal[OUTREACH]] = Field(max_length=len(OUTREACH))
    is_minor: bool
    guardian_consent: bool = False


@router.get("/api/public/form")
def form() -> dict:
    return {"courses": COURSES, "languages": LANGUAGES}


def from_form(body, **about) -> Arrival:
    """An arrival from the public form or the front desk."""
    if not body.phone and not body.email:
        raise HTTPException(422, "Give a phone number or an email address, so we can reply.")
    if body.is_minor and not body.guardian_consent:
        raise HTTPException(422, "Under 18: a parent or guardian must agree first.")
    return Arrival(
        provider_event_id=str(body.key), text=body.message, name=body.name, course=body.course, language=body.language,
        # Typed, so not proven: anyone can type somebody else's number.
        contacts=[{"kind": k, "value": v} for k, v in (("phone", body.phone), ("email", body.email)) if v],
        consent={c: c in body.consent for c in OUTREACH}, is_minor=body.is_minor, guardian_consent=body.is_minor and body.guardian_consent, **about)


@router.post("/api/public/enquiry")
def enquire(body: Enquiry) -> dict:
    """Always the same kind of answer, so it never tells a stranger that a number or email is already known."""
    # Made from the form's own secret key, so sending the same form again opens the same chat.
    token = hmac.new(core.config["INTERNAL_SECRET"].encode(), f"chat:{body.key}".encode(), hashlib.sha256).hexdigest()
    receive(from_form(body, channel="webchat", type="enquiry", provider="web-form", source="the enquiry page", chat_token=token))
    return {"ok": True, "chat": token}
