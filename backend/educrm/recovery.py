"""Opportunity Recovery: which leads are about to be lost, and why. Worked out from the timeline, so it is never out of date.

Only what happened counts. Nothing about who the student is goes into the score."""

import datetime as dt
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import CLOSED, Communication, FollowUp, Lead, Recovery, now
from .when import IST

UNANSWERED, OVERDUE, CLOSING, INCOMPLETE, UNDELIVERED = 30, 25, 20, 15, 10
AT_RISK = 30
REACHED = ("sent", "delivered", "joined", "completed")
NOT_REACHED = ("failed", "blocked")
FRESH = dt.timedelta(hours=1)  # A question younger than this is new, not neglected.
QUIET = dt.timedelta(hours=24)  # Once the student was reached, a deadline is not news again until the next day.


@dataclass
class Score:
    reasons: list[tuple[int, str]] = field(default_factory=list)  # points, in plain words
    waiting_since: dt.datetime | None = None
    missed_call: dt.datetime | None = None
    closes: dt.date | None = None
    incomplete: bool = False

    @property
    def points(self) -> int:
        return sum(p for p, _ in self.reasons)

    @property
    def at_risk(self) -> bool:
        only_new = len(self.reasons) == 1 and self.waiting_since and self.waiting_since > now() - FRESH
        return self.points >= AT_RISK and not only_new


def ago(at: dt.datetime) -> str:
    minutes = int((now() - at).total_seconds() // 60)
    for size, unit in ((1440, "day"), (60, "hour"), (1, "minute")):
        if n := minutes // size:
            return f"{n} {unit}{'s' if n > 1 else ''} ago"
    return "just now"


def scores(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, Score]:
    """Every one of these students whose lead is open and needs something."""
    at, outbound = Communication.at, Communication.direction == "outbound"
    history = {row[0]: row[1:] for row in db.execute(
        select(Communication.student_id, func.max(at).filter(Communication.direction == "inbound"),
               func.max(at).filter(outbound & Communication.status.in_(REACHED)), func.max(at).filter(outbound & Communication.status.in_(NOT_REACHED)))
        .where(Communication.student_id.in_(ids)).group_by(Communication.student_id))}
    missed = {}
    for f in db.scalars(select(FollowUp).where(FollowUp.student_id.in_(ids), FollowUp.promised, FollowUp.done_at.is_(None), FollowUp.due_at < now())
                        .order_by(FollowUp.due_at)):
        missed[f.student_id] = f.due_at  # The newest one.
    today, result = now().astimezone(IST).date(), {}
    for lead in db.scalars(select(Lead).where(Lead.student_id.in_(ids), Lead.stage.not_in(CLOSED))):
        wrote, reached, failed = history.get(lead.student_id, (None, None, None))
        due, s = missed.get(lead.student_id), Score()
        if wrote and (not reached or wrote > reached):
            s.waiting_since = wrote
            s.reasons.append((UNANSWERED, f"Wrote {ago(wrote)}, no answer yet"))
        if due and (not reached or due > reached):
            s.missed_call = due
            s.reasons.append((OVERDUE, f"Promised for {due.astimezone(IST):%a %I:%M %p}, not done".replace(" 0", " ")))
        if not reached or reached < now() - QUIET:
            days = lead.deadline and (lead.deadline - today).days
            if days is not None and 0 <= days <= 7:
                s.closes = lead.deadline
                s.reasons.append((CLOSING, f"Admission closes {'today' if not days else 'tomorrow' if days == 1 else f'in {days} days'}"))
            if lead.application == "incomplete":
                s.incomplete = True
                s.reasons.append((INCOMPLETE, "Application is not finished"))
        if failed and (not reached or failed > reached):
            s.reasons.append((UNDELIVERED, "The last message did not arrive"))
        if s.reasons:
            result[lead.student_id] = s
    return result


def score(db: Session, student_id: uuid.UUID) -> Score:
    return scores(db, [student_id]).get(student_id, Score())


def reached(db: Session, student_id: uuid.UUID, user_id: uuid.UUID, before: Score) -> None:
    """Call it when a message or call got through, with the score from before. Counts the lead if it was about to be lost."""
    if before.at_risk:
        db.add(Recovery(student_id=student_id, user_id=user_id, score=before.points))


def today_began() -> dt.datetime:
    return now().astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
