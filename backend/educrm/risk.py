"""Risk rules over a rolling 30 minutes. A high score means "needs review", never "guilty"."""

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import calls, core
from .core import Who, live, role
from .models import AuditEvent, SecurityAlert, StaffSession, User, now
from .redact import redact
from .students import Reason

router = APIRouter()
RISK_LOCK = 72160003
WINDOW, BURST = dt.timedelta(minutes=30), dt.timedelta(minutes=5)
VIEWS, VIEWS_POINTS, EXPORT_POINTS, UNASSIGNED_POINTS, LIMIT = 50, 40, 30, 20, 60
ONE_TRY = dt.timedelta(seconds=10)  # Opening one record asks for several things at once. That is one attempt.
NOT_ASSIGNED = "Not assigned to this person."


def signals(rows: list[AuditEvent]) -> list[tuple[int, str]]:
    """Points and plain words. The rows are one person's, oldest first."""
    found = []
    opened = [r for r in rows if r.action == "student.view" and r.decision == "allowed"]
    # An open record is read again after every change. Only going to another student is a new view.
    views = [r.at for n, r in enumerate(opened) if not n or r.student_id != opened[n - 1].student_id]
    most = max((sum(1 for v in views[i:] if v <= start + BURST) for i, start in enumerate(views)), default=0) if len(views) > VIEWS else 0
    if most > VIEWS:
        found.append((VIEWS_POINTS, f"{most} student records opened in 5 minutes"))
    if exports := sum(1 for r in rows if r.action == "export"):
        found.append((EXPORT_POINTS * exports, f"{exports} export attempt{'s' if exports > 1 else ''}"))
    tries, last = 0, {}
    for r in rows:
        if r.reason == NOT_ASSIGNED and r.decision == "refused" and (r.student_id not in last or r.at > last[r.student_id] + ONE_TRY):
            tries, last[r.student_id] = tries + 1, r.at
    if tries:
        found.append((UNASSIGNED_POINTS * tries, f"{tries} attempt{'s' if tries > 1 else ''} on students of other counsellors"))
    return found


def watch(who: Who, action: str, decision: str, reason: str) -> None:
    """Runs after every audit row. Locks the person's sessions at 60 points."""
    if not (action in ("export", "student.view") or reason == NOT_ASSIGNED and decision == "refused"):
        return
    user = who.user
    with Session(core.engine) as db:
        db.execute(select(func.pg_advisory_xact_lock(RISK_LOCK)))
        # A manager's review wipes the slate, or the next click would lock the person again.
        reviewed = db.scalar(select(func.max(SecurityAlert.closed_at)).where(SecurityAlert.user_id == user.id))
        since = max(filter(None, (now() - WINDOW, reviewed)))
        rows = db.scalars(select(AuditEvent).where(AuditEvent.user_id == user.id, AuditEvent.at > since).order_by(AuditEvent.id)).all()
        found = signals(rows)
        score, why = sum(p for p, _ in found), [text for _, text in found]
        if score < LIMIT or db.scalar(select(SecurityAlert.id).where(SecurityAlert.user_id == user.id, SecurityAlert.closed_at.is_(None))):
            return
        # A manager is reported but not locked: with one manager, nobody could unlock them.
        lock = user.role != "manager"
        db.add(SecurityAlert(user_id=user.id, score=score, signals=why, locked=lock))
        text = f"Needs review, {score} points: {', '.join(why)}."
        core.audit.write("risk", "refused", f"{'Session locked. ' if lock else ''}{text}", ip=who.ip, user_id=user.id, device_id=who.device.id, session_id=who.session.id)
        if lock:
            db.execute(update(StaffSession).where(StaffSession.user_id == user.id, StaffSession.ended_at.is_(None)).values(locked_at=now(), lock_reason=text))
        db.commit()
    live.lists_changed()
    if lock:
        live.close("This session is locked and needs review.", user_id=user.id)
        calls.end_calls_of([user.id])


core.log_watchers.append(watch)


@router.get("/api/alerts")
def alerts(who: Who = role("manager")) -> list[dict]:
    with Session(core.engine) as db:
        staff = dict(db.execute(select(User.id, User.name)).all())
        return [{"id": str(a.id), "staff": staff[a.user_id], "score": a.score, "signals": a.signals, "locked": a.locked, "at": a.at.isoformat(),
                 "closed_at": a.closed_at and a.closed_at.isoformat(), "closed_by": staff.get(a.closed_by), "closed_reason": a.closed_reason}
                for a in db.scalars(select(SecurityAlert).order_by(SecurityAlert.closed_at.is_not(None), SecurityAlert.at.desc()).limit(10))]


def close_alerts(db: Session, user_id: uuid.UUID, by: uuid.UUID, reason: str) -> None:
    db.execute(update(SecurityAlert).where(SecurityAlert.user_id == user_id, SecurityAlert.closed_at.is_(None))
               .values(closed_at=now(), closed_by=by, closed_reason=reason))


class Review(BaseModel):
    reason: Reason


@router.post("/api/alerts/{alert_id}/close")
def close_alert(alert_id: uuid.UUID, body: Review, who: Who = role("manager")) -> dict:
    """The manager looked into it. Unlocks the person if the alert had locked them."""
    reason = redact(body.reason)[0]
    with Session(core.engine) as db:
        alert = db.scalar(select(SecurityAlert).where(SecurityAlert.id == alert_id).with_for_update())
        if not alert:
            raise HTTPException(404, "No such alert.")
        if alert.closed_at:
            raise HTTPException(409, "Someone already reviewed this one.")
        who.log("session.unlock" if alert.locked else "alert.review", "allowed", reason, alert=str(alert_id))
        close_alerts(db, alert.user_id, who.user.id, reason)
        if alert.locked:
            db.execute(update(StaffSession).where(StaffSession.user_id == alert.user_id, StaffSession.ended_at.is_(None)).values(locked_at=None, lock_reason=None))
        db.commit()
    live.lists_changed()
    return {"ok": True}
