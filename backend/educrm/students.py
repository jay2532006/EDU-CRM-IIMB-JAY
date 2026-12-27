"""Student records, the timeline, the pipeline and possible duplicates."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import core
from .core import Who, engine, get_student, role, signed_in, visible_students
from .intake import allocate, keep_found_contacts
from .messages import CHANNEL_NAME, why_not
from .models import (STAGES, Assignment, CallSession, ChatSession, Communication, Consent, FollowUp, Lead, MatchReview, PipelineEvent, Recovery,
                     Student, User, now)
from .redact import redact

# Changes are logged before they are committed: better logged and not done than done and not logged.
router = APIRouter()
PAGE = 25

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200)]
Stage = Literal[STAGES]


def cards(db: Session, students: list[Student]) -> list[dict]:
    ids = [s.id for s in students]
    owners = dict(db.execute(select(Assignment.student_id, User.name).join(User, User.id == Assignment.user_id)
                             .where(Assignment.student_id.in_(ids), Assignment.ended_at.is_(None))).all())
    leads = {lead.student_id: lead for lead in db.scalars(select(Lead).where(Lead.student_id.in_(ids)))}
    return [{"id": str(s.id), "name": s.name, "course": s.course, "language": s.language, "phone": s.phone_masked, "email": s.email_masked,
             "is_minor": s.is_minor, "is_synthetic": s.is_synthetic, "is_provisional": s.is_provisional, "counsellor": owners.get(s.id),
             "stage": leads[s.id].stage, "source": leads[s.id].source} for s in students]


def paged(db: Session, query, page: int) -> tuple[list[Student], int]:
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return db.scalars(query.limit(PAGE).offset((page - 1) * PAGE)).all(), total


def log_list(who: Who, shown: list[dict]) -> None:
    who.log("student.list", "allowed", "Permitted students only.", student_ids=[c["id"] for c in shown])


class Search(BaseModel):
    name: str = ""
    page: int = 1


@router.post("/api/students/search")
def search_students(body: Search, who: Who = Depends(signed_in)) -> dict:
    """POST, not GET, so a phone number typed into the search box never becomes part of a URL."""
    page, name = max(body.page, 1), body.name.strip()
    matches = Student.name.icontains(name, autoescape=True) & Student.merged_into.is_(None)
    with Session(engine) as db:
        students, total = paged(db, visible_students(who).where(matches).order_by(Student.created_at.desc(), Student.id), page)
        hidden = db.scalar(select(func.count()).where(matches)) - total if name else 0
        shown = cards(db, students)
    if hidden:
        who.log("student.search", "refused", "The search also matched students not assigned to this person.", hidden=hidden)
    log_list(who, shown)
    return {"students": shown, "total": total, "page": page, "pages": max(1, -(-total // PAGE))}


# Exports exist only to refuse. Declared before /api/students/{student_id}, which would match first.
@router.api_route("/api/export", methods=["GET", "POST"])
@router.api_route("/api/students/export", methods=["GET", "POST"])
def export(who: Who = Depends(signed_in)):
    who.log("export", "refused", "Exports are never allowed.")
    raise HTTPException(403, "Exports are blocked for every role. This attempt has been recorded.")


@router.get("/api/students/{student_id}")
def view_student(student_id: str, who: Who = Depends(signed_in)) -> dict:
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.view")
        lead = db.scalar(select(Lead).where(Lead.student_id == student.id))
        assignment = db.scalar(select(Assignment).where(Assignment.student_id == student.id, Assignment.ended_at.is_(None)))
        followups = db.scalars(select(FollowUp).where(FollowUp.student_id == student.id, FollowUp.done_at.is_(None)).order_by(FollowUp.due_at))
        newest = select(Consent).where(Consent.student_id == student.id).order_by(Consent.at)
        # Web chat and video are opened by the student, so they are allowed until withdrawn.
        consent = {"webchat": True, "video": True} | {c.channel: c.granted for c in db.scalars(newest)}
        result = cards(db, [student])[0] | {
            "deadline": lead.deadline and lead.deadline.isoformat(), "application": lead.application,
            "assigned_why": assignment and assignment.reason, "guardian_consent": student.guardian_consent,
            "consent": {c: consent.get(c, False) for c in CHANNEL_NAME}, "blocked": {c: why_not(db, student, c) for c in CHANNEL_NAME},
            "followups": [{"id": str(f.id), "what": f.what, "due_at": f.due_at.isoformat(), "promised": f.promised,
                           "overdue": f.due_at < now()} for f in followups]}
    who.log("student.view", "allowed", "Permitted by role.", student.id)
    return result


@router.get("/api/students/{student_id}/timeline")
def timeline(student_id: str, page: int = 1, who: Who = Depends(signed_in)) -> dict:
    """Every channel, stage move and assignment in one list, newest first."""
    page = min(max(page, 1), 1000)
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.timeline")
        # Enough of each kind to fill every page up to this one, plus one to know whether there is more.
        reach = page * PAGE + 1
        people = dict(db.execute(select(User.id, User.name)).all())
        items = [{"id": str(c.id), "at": c.at, "kind": "message", "channel": c.channel, "direction": c.direction, "type": c.type, "text": c.content,
                  "status": c.status, "provider": c.provider, "is_simulated": c.is_simulated, "staff": people.get(c.user_id)}
                 for c in db.scalars(select(Communication).where(Communication.student_id == student.id)
                                     .order_by(Communication.at.desc()).limit(reach))]
        items += [{"id": str(p.id), "at": p.at, "kind": "stage", "from": p.from_stage, "to": p.to_stage, "text": p.reason, "staff": people.get(p.user_id)}
                  for p in db.scalars(select(PipelineEvent).join(Lead).where(Lead.student_id == student.id)
                                      .order_by(PipelineEvent.at.desc()).limit(reach))]
        items += [{"id": str(a.id), "at": a.created_at, "kind": "assigned", "to": people[a.user_id], "text": a.reason, "staff": people.get(a.assigned_by)}
                  for a in db.scalars(select(Assignment).where(Assignment.student_id == student.id)
                                      .order_by(Assignment.created_at.desc()).limit(reach))]
    items.sort(key=lambda i: (i["at"], i["id"]), reverse=True)
    who.log("student.timeline", "allowed", "Permitted by role.", student.id)
    return {"items": [i | {"at": i["at"].isoformat()} for i in items[(page - 1) * PAGE:page * PAGE]], "page": page, "more": len(items) > page * PAGE}


class ContactIn(BaseModel):
    kind: Literal["phone", "email"]
    value: Annotated[str, StringConstraints(max_length=200)]


@router.post("/api/students/{student_id}/contacts")
def add_contact(student_id: str, body: ContactIn, who: Who = Depends(signed_in)) -> dict:
    """The raw value passes through to the vault process and is never stored, logged or returned here."""
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.contact")
        reply = core.vault_call("/contacts", {"student_id": str(student.id), "kind": body.kind, "value": body.value})
        setattr(student, f"{body.kind}_masked", reply["masked"])
        who.log("student.contact", "allowed", f"New {body.kind} sent to the vault.", student.id)
        db.commit()
        core.lead_changed(db, student.id)
        return cards(db, [student])[0]


class NoteIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


@router.post("/api/students/{student_id}/notes")
def add_note(student_id: str, body: NoteIn, who: Who = Depends(signed_in)) -> dict:
    """Contacts typed into a note go to the vault. Only the redacted text is stored."""
    text, found = redact(body.text)
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.note")
        keep_found_contacts(student, found)
        db.add(Communication(student_id=student.id, channel="note", direction="internal", type="note", content=text, provider="staff",
                             provider_event_id=str(uuid.uuid4()), status="saved", user_id=who.user.id))
        who.log("student.note", "allowed", "Note added.", student.id, contacts_hidden=len(found))
        db.commit()
        core.lead_changed(db, student.id)
    return {"contacts_hidden": len(found)}


# ---------- pipeline ----------

class Move(BaseModel):
    expected: Stage  # The stage the person saw, so two people cannot overwrite each other.
    to: Stage
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


@router.post("/api/students/{student_id}/stage")
def move_stage(student_id: str, body: Move, who: Who = Depends(signed_in)) -> dict:
    reason = redact(body.reason)[0]
    if body.to == "Lost" and len(reason) < 5:
        raise HTTPException(422, "Say why this lead was lost.")
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.stage")
        lead = db.scalar(select(Lead).where(Lead.student_id == student.id).with_for_update())
        if lead.stage != body.expected:
            raise HTTPException(409, f"Someone already moved this lead to {lead.stage}.")
        if lead.stage != body.to:
            db.add(PipelineEvent(lead_id=lead.id, from_stage=lead.stage, to_stage=body.to, user_id=who.user.id, reason=reason or None))
            who.log("student.stage", "allowed", f"{lead.stage} to {body.to}.", student.id)
            lead.stage = body.to
            db.commit()
            core.lead_changed(db, student.id)
        return cards(db, [student])[0]


@router.get("/api/pipeline")
def pipeline(stage: Stage | None = None, page: int = 1, who: Who = Depends(signed_in)) -> list[dict]:
    """The first page of every column, or one page of one column."""
    page = max(page, 1) if stage else 1
    columns = []
    with Session(engine) as db:
        for name in (stage,) if stage else STAGES:
            query = (visible_students(who).join(Lead, Lead.student_id == Student.id).where(Lead.stage == name)
                     .order_by(Lead.created_at.desc(), Student.id))
            students, total = paged(db, query, page)
            columns.append({"stage": name, "total": total, "students": cards(db, students)})
    log_list(who, [c for column in columns for c in column["students"]])
    return columns


# ---------- who looks after a student ----------

def assignable(who: Who):
    query = select(User).where(User.role == "counsellor", User.active)
    return query if who.user.role == "manager" else query.where(User.team_id == who.user.team_id)


@router.get("/api/counsellors")
def counsellors(who: Who = role("team_lead", "manager")) -> list[dict]:
    with Session(engine) as db:
        return [{"id": str(u.id), "name": u.name} for u in db.scalars(assignable(who).order_by(User.name))]


class Reassign(BaseModel):
    user_id: uuid.UUID
    reason: Reason


@router.post("/api/students/{student_id}/reassign")
def reassign(student_id: str, body: Reassign, who: Who = role("team_lead", "manager")) -> dict:
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.reassign")
        target = db.scalar(assignable(who).where(User.id == body.user_id))
        if not target:
            who.log("student.reassign", "refused", "That person is outside this team.", student.id)
            raise HTTPException(403, "You can only assign to a counsellor in your team.")
        one_at_a_time(db, student.id)
        reason, before = redact(body.reason)[0], core.owner_of(db, student.id)
        end_assignment(db, student.id)
        db.add(Assignment(student_id=student.id, user_id=target.id, assigned_by=who.user.id, reason=reason))
        who.log("student.reassign", "allowed", reason, student.id, to=str(target.id))
        db.commit()
        core.lead_changed(db, student.id, also=before)
        return cards(db, [student])[0]


def one_at_a_time(db: Session, student_id: uuid.UUID) -> None:
    """Two people assigning the same student take turns, instead of one of them getting an error."""
    db.execute(select(Lead.id).where(Lead.student_id == student_id).with_for_update())


def end_assignment(db: Session, student_id: uuid.UUID) -> None:
    db.execute(update(Assignment).where(Assignment.student_id == student_id, Assignment.ended_at.is_(None)).values(ended_at=now()))


@router.post("/api/students/{student_id}/allocate")
def allocate_now(student_id: str, who: Who = role("team_lead", "manager")) -> dict:
    with Session(engine) as db:
        student = get_student(db, who, student_id, "student.allocate")
        one_at_a_time(db, student.id)
        if core.owner_of(db, student.id):
            raise HTTPException(409, "This student already has a counsellor.")
        if not (chosen := allocate(db, student, assignable(who), who.user.id)):
            raise HTTPException(409, f"Nobody on shift with room handles {student.course}. Assign someone by name.")
        who.log("student.allocate", "allowed", "Allocated by the scoring rules.", student.id, to=str(chosen.id))
        db.commit()
        core.lead_changed(db, student.id)
        return cards(db, [student])[0]


# ---------- possible duplicates ----------

def current(db: Session, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Follows merges, so a candidate that was merged since stands for the student it became."""
    found = {}
    while missing := set(ids) - set(found):
        found |= dict(db.execute(select(Student.id, Student.merged_into).where(Student.id.in_(missing))).all())
        ids = [*ids, *(m for m in found.values() if m)]
    return {i for i, merged in found.items() if not merged}


@router.get("/api/reviews")
def list_reviews(who: Who = role("team_lead", "manager")) -> list[dict]:
    result = []
    with Session(engine) as db:
        open_reviews = db.execute(select(MatchReview, Student).join(Student, Student.id == MatchReview.student_id)
                                  .where(MatchReview.status == "open", Student.id.in_(visible_students(who).with_only_columns(Student.id)))
                                  .order_by(MatchReview.created_at.desc()).limit(PAGE)).all()
        for review, student in open_reviews:
            ids = current(db, review.candidate_ids) - {student.id}
            matches = db.scalars(visible_students(who).where(Student.id.in_(ids)).order_by(Student.name)).all()
            # The same name on the same contact is probably the same person. A different name is probably family.
            same_name = [m for m in matches if m.name.casefold() == student.name.casefold()]
            result.append({"id": str(review.id), "at": review.created_at.isoformat(), "student": cards(db, [student])[0],
                           "matches": cards(db, matches), "hidden": len(ids) - len(matches),
                           "suggested": str(same_name[0].id) if same_name else None})
    log_list(who, [c for r in result for c in (r["student"], *r["matches"])])
    return result


class Verdict(BaseModel):
    student_id: uuid.UUID | None = None  # Which match it is, when it is the same person.


@router.post("/api/reviews/{review_id}/{verdict}")
def decide_review(review_id: uuid.UUID, verdict: Literal["same", "different"], body: Verdict, who: Who = role("team_lead", "manager")) -> dict:
    with Session(engine) as db:
        review = db.scalar(select(MatchReview).where(MatchReview.id == review_id).with_for_update())
        extra = db.scalar(visible_students(who).where(Student.id == review.student_id)) if review else None
        if not extra:
            who.log("student.review", "refused", "Not assigned to this person.")
            raise HTTPException(403, core.NOT_AVAILABLE)
        if review.status != "open":
            raise HTTPException(409, "Someone already decided this one.")
        review.status, review.decided_by, before = verdict, who.user.id, core.owner_of(db, extra.id)
        if verdict == "different":
            who.log("student.review", "allowed", "Kept as a separate student.", extra.id)
            db.commit()
            core.lead_changed(db, extra.id)
            return cards(db, [extra])[0]
        if body.student_id not in current(db, review.candidate_ids) - {extra.id}:
            raise HTTPException(422, "Choose which student it is.")
        keep = get_student(db, who, str(body.student_id), "student.review")
        merge(db, extra, keep)
        who.log("student.review", "allowed", "Joined with the same person's record.", keep.id, joined=str(extra.id))
        db.commit()
        core.lead_changed(db, keep.id, also=before)
        return cards(db, [keep])[0]


def merge(db: Session, extra: Student, keep: Student) -> None:
    """Moves everything to `keep`. The extra record stays, hidden, so the audit log still makes sense."""
    # The vault first: repeating this step is harmless if saving the rest fails.
    core.vault_call("/merge", {"source": str(extra.id), "target": str(keep.id)})
    for table in (Communication, FollowUp, Consent, ChatSession, CallSession, Recovery):
        db.execute(update(table).where(table.student_id == extra.id).values(student_id=keep.id))
    keep.phone_masked = keep.phone_masked or extra.phone_masked
    keep.email_masked = keep.email_masked or extra.email_masked
    end_assignment(db, extra.id)
    extra.merged_into = keep.id
