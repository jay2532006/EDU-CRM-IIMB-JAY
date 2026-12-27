"""The audit log: a hash chain in the database, with checkpoints in a file outside it."""

import hashlib
import json
import uuid
from collections.abc import Callable

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from .models import AuditEvent, now
from .settings import CHECKPOINTS

LOCK = 72160001
GENESIS = "0" * 64
FIELDS = ("id", "at", "user_id", "device_id", "session_id", "student_id", "action", "decision", "reason", "ip", "details")


def chain_hash(previous: str, event) -> str:
    values = {f: getattr(event, f) for f in FIELDS}
    values["at"] = values["at"].astimezone(tz=now().tzinfo).isoformat(timespec="microseconds")
    canonical = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(previous.encode() + canonical.encode()).hexdigest()


class AuditLog:
    def __init__(self, engine: Engine, on_event: Callable[[AuditEvent], None]):
        self._engine, self._on_event = engine, on_event

    def write(self, action: str, decision: str, reason: str, *, ip: str = "", user_id: uuid.UUID | None = None,
              device_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None,
              student_id: uuid.UUID | None = None, details: dict | None = None) -> None:
        """Commits before returning. If it fails, the request fails, so nothing is shown unlogged."""
        with Session(self._engine, expire_on_commit=False) as db:
            db.execute(select(func.pg_advisory_xact_lock(LOCK)))
            last = db.execute(select(AuditEvent.id, AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)).first()
            event = AuditEvent(id=last.id + 1 if last else 1, at=now(), action=action, decision=decision, reason=reason,
                               ip=ip, user_id=user_id, device_id=device_id, session_id=session_id,
                               student_id=student_id, details=details or {}, prev_hash=last.hash if last else GENESIS)
            event.hash = chain_hash(event.prev_hash, event)
            db.add(event)
            db.commit()
        with open(CHECKPOINTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": event.id, "hash": event.hash}) + "\n")
        self._on_event(event)

    def verify(self) -> dict:
        """Recomputes the chain and compares it with the checkpoints. Names the first broken row."""
        saved = {}
        if CHECKPOINTS.exists():
            for line in CHECKPOINTS.read_text("utf-8").splitlines():
                entry = json.loads(line)
                saved[entry["id"]] = entry["hash"]
        previous, expected = GENESIS, 1

        def broken(row: int, why: str) -> dict:
            return {"ok": False, "broken_row": row, "why": why, "checked": expected - 1}

        with Session(self._engine) as db:
            for event in db.scalars(select(AuditEvent).order_by(AuditEvent.id).execution_options(yield_per=500)):
                if event.id != expected:
                    return broken(expected, "This row is missing.")
                if event.prev_hash != previous or event.hash != chain_hash(previous, event):
                    return broken(event.id, "This row was changed after it was written.")
                if event.id in saved and saved[event.id] != event.hash:
                    return broken(event.id, "This row does not match the checkpoint kept outside the database.")
                previous, expected = event.hash, expected + 1
        if missing := [i for i in saved if i >= expected]:
            return broken(min(missing), "This row is missing.")
        return {"ok": True, "broken_row": None, "why": "", "checked": expected - 1}
