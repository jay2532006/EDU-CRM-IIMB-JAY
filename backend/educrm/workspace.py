"""The counsellor's day: the recovery queue, a draft to start from, follow-ups, and the team lead's and manager's overview."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import ai, core, recovery
from .core import Who, get_student, role, signed_in, visible_students
from .messages import why_not
from .models import CLOSED, STAGES, Assignment, Communication, FollowUp, Lead, PipelineEvent, Recovery, Student, User, now
from .redact import redact
from .students import PAGE, assignable, cards, log_list
from .when import IST

router = APIRouter()
WAYS = ("webchat", "whatsapp", "email", "sms")
ARTICLE = {"Scholarship": "the ", "Hostel": "the ", "Entrance score": "the ", "Campus visit": "a "}


# ---------- opportunity recovery ----------

def ranked(db: Session, who: Who) -> list[tuple[uuid.UUID, recovery.Score]]:
    ids = db.scalars(visible_students(who).with_only_columns(Student.id)).all()
    # The longest wait first among equals.
    return sorted(recovery.scores(db, ids).items(), key=lambda i: (-i[1].points, i[1].waiting_since or now(), i[0]))


@router.get("/api/recovery")
def queue(who: Who = Depends(signed_in)) -> dict:
    with Session(core.engine) as db:
        everyone = ranked(db, who)
        shown = everyone[:PAGE]
        students_shown = [i for i, _ in shown]
        students = {str(s.id): s for s in db.scalars(select(Student).where(Student.id.in_(students_shown)))}
        by_id = {c["id"]: c for c in cards(db, list(students.values()))}
        recovered = db.scalar(select(func.count(func.distinct(Recovery.student_id))).where(
            Recovery.at >= recovery.today_began(), Recovery.student_id.in_(visible_students(who).with_only_columns(Student.id))))
        why = dict(db.execute(select(Assignment.student_id, Assignment.reason).where(Assignment.student_id.in_(students_shown), Assignment.ended_at.is_(None))).all())
    items = [by_id[str(i)] | {"points": s.points, "at_risk": s.at_risk, "reasons": [{"points": p, "text": t} for p, t in s.reasons], "assigned_why": why.get(i)} for i, s in shown]
    log_list(who, items)
    return {"items": items, "total": len(everyone), "at_risk": sum(s.at_risk for _, s in everyone), "recovered_today": recovered}


def best_channel(db: Session, student: Student) -> str | None:
    """Where the student last wrote, then the usual order. Skips a channel that is not allowed or that just failed."""
    last = db.scalar(select(Communication.channel).where(Communication.student_id == student.id, Communication.direction == "inbound", Communication.channel.in_(WAYS))
                     .order_by(Communication.at.desc()).limit(1))
    for channel in dict.fromkeys(filter(None, (last, *WAYS))):
        if why_not(db, student, channel):
            continue
        newest = db.scalar(select(Communication.status).where(Communication.student_id == student.id, Communication.direction == "outbound", Communication.channel == channel)
                           .order_by(Communication.at.desc()).limit(1))
        if newest not in recovery.NOT_REACHED:
            return channel
    return None


def draft_text(student: Student, score: recovery.Score, asked: list[str]) -> str:
    """A starting point from fixed sentences. It promises nothing and states no fee, date or rule that is not in the record."""
    parts = [f"Hello {student.name.split()[0]},"]
    about = " and ".join(ARTICLE.get(t, "") + t[:1].lower() + t[1:] for t in dict.fromkeys(asked[:2]))
    if score.missed_call:
        parts.append(f"I am sorry I did not call you on {score.missed_call.astimezone(IST):%A} as promised.")
    elif score.waiting_since:
        parts.append("thank you for your message.")
    if score.waiting_since and about:
        parts.append(f"You asked about {about}.")
    if score.closes or score.incomplete:
        closes = f"closes on {score.closes:%A, %d %B}".replace(" 0", " ") if score.closes else "is open"
        parts.append(f"{'your' if len(parts) == 1 else 'Your'} {student.course} application {closes}{' and is not finished yet' if score.incomplete else ''}."
                     " Which part can I help you with today?")
    else:
        parts.append(f"{'when' if len(parts) == 1 else 'When'} is a good time to talk today?")
    return " ".join(parts)


@router.get("/api/students/{student_id}/draft")
def draft(student_id: str, who: Who = Depends(signed_in)) -> dict:
    """"Recover now": the best permitted channel and a text to edit. Nothing is sent."""
    with Session(core.engine) as db:
        student = get_student(db, who, student_id, "student.draft")
        score = recovery.score(db, student.id)
        asked = [t for x in reversed(ai.read_lines(db, student.id)) if x.speaker == "Student" and score.waiting_since and x.event.at >= score.waiting_since
                 for t in ai.topics(x.text)]
        result = {"channel": best_channel(db, student), "text": draft_text(student, score, asked)}
    who.log("student.draft", "allowed", "Permitted by role.", student.id)
    return result


# ---------- follow-ups ----------

What = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


def follow_up_rows(db: Session, students) -> list[dict]:
    rows = db.execute(select(FollowUp, Student.name, User.name).join(Student, Student.id == FollowUp.student_id).join(User, User.id == FollowUp.user_id)
                      .where(FollowUp.student_id.in_(students.with_only_columns(Student.id)), FollowUp.done_at.is_(None)).order_by(FollowUp.due_at, FollowUp.id)).all()
    return [{"id": str(f.id), "student": str(f.student_id), "name": name, "staff": staff, "what": f.what, "due_at": f.due_at.isoformat(), "promised": f.promised,
             "overdue": f.due_at < now()} for f, name, staff in rows]


@router.get("/api/followups")
def follow_ups(page: int = 1, who: Who = Depends(signed_in)) -> dict:
    page = max(page, 1)
    with Session(core.engine) as db:
        rows = follow_up_rows(db, visible_students(who))
    shown = rows[(page - 1) * PAGE:page * PAGE]
    who.log("student.list", "allowed", "Permitted students only.", student_ids=[r["student"] for r in shown])
    return {"items": shown, "total": len(rows), "overdue": sum(r["overdue"] for r in rows), "page": page, "pages": max(1, -(-len(rows) // PAGE))}


def not_past(due: dt.datetime) -> None:
    if not now() - dt.timedelta(minutes=5) < due < now() + dt.timedelta(days=366):
        raise HTTPException(422, "Choose a time from now on, within a year.")


class NewTask(BaseModel):
    what: What
    due_at: AwareDatetime
    source: uuid.UUID | None = None  # The message with the promise.


@router.post("/api/students/{student_id}/followups")
def add_follow_up(student_id: str, body: NewTask, who: Who = Depends(signed_in)) -> dict:
    not_past(body.due_at)
    with Session(core.engine) as db:
        student = get_student(db, who, student_id, "student.followup")
        db.execute(select(Lead.id).where(Lead.student_id == student.id).with_for_update())  # A double click makes one task.
        if body.source:
            if not db.scalar(select(Communication.id).where(Communication.id == body.source, Communication.student_id == student.id)):
                raise HTTPException(422, "That message is not on this student's timeline.")
            if db.scalar(select(FollowUp.id).where(FollowUp.source_event_id == body.source, FollowUp.done_at.is_(None))):
                raise HTTPException(409, "This promise already has a task.")
        owner = core.owner_of(db, student.id)
        db.add(FollowUp(student_id=student.id, user_id=owner.id if owner else who.user.id, what=redact(body.what)[0], due_at=body.due_at, promised=bool(body.source),
                        source_event_id=body.source))
        who.log("student.followup", "allowed", "Task made from a promise." if body.source else "Task added.", student.id)
        db.commit()
        core.lead_changed(db, student.id)
    return {"ok": True}


class Change(BaseModel):
    due_at: AwareDatetime | None = None  # Empty means done.


@router.post("/api/students/{student_id}/followups/{followup_id}")
def change_follow_up(student_id: str, followup_id: uuid.UUID, body: Change, who: Who = Depends(signed_in)) -> dict:
    if body.due_at:
        not_past(body.due_at)
    with Session(core.engine) as db:
        student = get_student(db, who, student_id, "student.followup")
        task = db.scalar(select(FollowUp).where(FollowUp.id == followup_id, FollowUp.student_id == student.id).with_for_update())
        if not task:
            raise HTTPException(404, "No such task.")
        if task.done_at:
            raise HTTPException(409, "This task is already done.")
        if body.due_at:
            task.due_at = body.due_at
        else:
            task.done_at = now()
        who.log("student.followup", "allowed", "Task moved." if body.due_at else "Task done.", student.id)
        db.commit()
        core.lead_changed(db, student.id)
    return {"ok": True}


# ---------- team lead and manager ----------

@router.get("/api/team")
def team(who: Who = role("team_lead", "manager")) -> dict:
    """Unassigned leads, who is busy, and what is late."""
    with Session(core.engine) as db:
        mine = visible_students(who)
        assigned = select(Assignment.student_id).where(Assignment.ended_at.is_(None))
        free = db.scalars(mine.where(Student.id.not_in(assigned)).order_by(Student.created_at).limit(PAGE)).all()
        load = dict(db.execute(select(Assignment.user_id, func.count()).join(Lead, Lead.student_id == Assignment.student_id)
                               .where(Assignment.ended_at.is_(None), Lead.stage.not_in(CLOSED)).group_by(Assignment.user_id)).all())
        owners = dict(db.execute(select(Assignment.student_id, Assignment.user_id).where(Assignment.ended_at.is_(None))).all())
        risky = [owners.get(i) for i, s in ranked(db, who) if s.at_risk]
        late = [f for f in follow_up_rows(db, mine) if f["overdue"]]
        online = {s.user_id for s in list(core.live.sockets.values())}
        people = [{"id": str(u.id), "name": u.name, "load": load.get(u.id, 0), "capacity": u.capacity, "on_shift": u.on_shift, "online": u.id in online,
                   "courses": u.courses, "at_risk": risky.count(u.id)} for u in db.scalars(assignable(who).order_by(User.name))]
        shown = cards(db, free)
    log_list(who, shown + [{"id": f["student"]} for f in late[:PAGE]])
    return {"unassigned": shown, "people": people, "late": late[:PAGE]}


@router.get("/api/funnel")
def funnel(who: Who = role("manager")) -> dict:
    """How many leads ever reached each stage, and where they are now. Counts only."""
    with Session(core.engine) as db:
        alive = select(Lead.id).join(Student, Student.id == Lead.student_id).where(Student.merged_into.is_(None))
        ever = dict(db.execute(select(PipelineEvent.to_stage, func.count(func.distinct(PipelineEvent.lead_id))).where(PipelineEvent.lead_id.in_(alive))
                               .group_by(PipelineEvent.to_stage)).all())
        here = dict(db.execute(select(Lead.stage, func.count()).where(Lead.id.in_(alive)).group_by(Lead.stage)).all())
    return {"stages": [{"stage": s, "reached": ever.get(s, 0), "now": here.get(s, 0)} for s in STAGES]}
