"""What every CRM route shares: settings, database, audit log, live connections and identity checks."""

import asyncio
import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from fastapi import Depends, HTTPException, Request, WebSocket
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from . import gate, redact, settings
from .audit import AuditLog
from .models import Assignment, AuditEvent, Device, StaffSession, Student, User, make_engine, now

COOKIE = "__Host-educrm"
NOT_AVAILABLE = "This student isn't available to you."

config = settings.load("api")
engine = make_engine("educrm_api", config["CRM_DB_PASSWORD"])
broker = httpx.Client(base_url=f"http://127.0.0.1:{settings.BROKER_PORT}", timeout=5,
                      headers={"X-Internal-Secret": config["INTERNAL_SECRET"]})


# Filled by the modules that react to changes, which import this one.
log_watchers: list[Callable] = []  # who, action, decision, reason
lead_watchers: list[Callable] = []  # student id


def vault_call(path: str, body: dict) -> dict:
    try:
        reply = broker.post(path, json=body)
    except httpx.HTTPError:
        raise HTTPException(503, "The contact vault is not reachable. Nothing was saved.") from None
    if reply.status_code == 422:
        raise HTTPException(422, reply.json()["detail"])  # The vault's own wording, which never repeats the value.
    if reply.status_code != 200:
        raise HTTPException(503, "The contact vault refused the request. Nothing was saved.")
    return reply.json()


class Live:
    """Open staff WebSockets. shortcut: held in memory, needs a shared bus if api ever runs as several processes."""

    def __init__(self):
        self.sockets: dict[WebSocket, StaffSession] = {}
        self.visitors: dict[WebSocket, uuid.UUID] = {}  # Public chat pages, by chat.
        self.loop: asyncio.AbstractEventLoop | None = None

    def _run(self, coroutine) -> None:
        asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    async def _send(self, socket: WebSocket, message: dict) -> None:
        try:
            await socket.send_json(message)
        except Exception:  # The browser left between the check and the send.
            self.sockets.pop(socket, None)
            self.visitors.pop(socket, None)

    async def _close(self, socket: WebSocket, reason: str) -> None:
        self.sockets.pop(socket, None)
        try:
            await socket.close(4403, reason)
        except Exception:
            pass

    def to_managers(self, message: dict, *also: str) -> None:
        for socket, session in list(self.sockets.items()):
            if session.user.role in ("manager", *also):
                self._run(self._send(socket, message))

    def to_visitor(self, chat_id: uuid.UUID) -> None:
        for socket, chat in list(self.visitors.items()):
            if chat == chat_id:
                self._run(self._send(socket, {"type": "changed"}))

    def lists_changed(self) -> None:
        """Tells manager and team screens to read devices, sessions and who is here again. Call it after the change is saved."""
        self.to_managers({"type": "changed"}, "team_lead")

    def close(self, reason: str, **match: uuid.UUID) -> None:
        """Close every socket whose session has these values, such as device_id=..."""
        for socket, session in list(self.sockets.items()):
            if all(getattr(session, k) == v for k, v in match.items()):
                self._run(self._close(socket, reason))


live = Live()


def describe(event: AuditEvent, staff: dict[uuid.UUID, str], devices: dict[uuid.UUID, str]) -> dict:
    """An audit row for the screen. Student names stay out: they would reveal that a refused record exists."""
    return {"id": event.id, "at": event.at.isoformat(), "staff": staff.get(event.user_id), "device": devices.get(event.device_id),
            "student": str(event.student_id)[:8] if event.student_id else None, "action": event.action,
            "decision": event.decision, "reason": event.reason, "ip": event.ip}


def names(db: Session) -> tuple[dict, dict]:
    return (dict(db.execute(select(User.id, User.name)).all()),
            dict(db.execute(select(Device.id, Device.name)).all()))


def tell_managers(event: AuditEvent) -> None:
    if not live.sockets:
        return
    if event.decision == "refused":
        with Session(engine) as db:
            live.to_managers({"type": "refused", "event": describe(event, *names(db))})
    elif event.action in ("login", "logout"):
        live.lists_changed()


audit = AuditLog(engine, tell_managers)


# ---------- who is asking ----------

def find_device(fingerprint: str) -> Device | None:
    with Session(engine, expire_on_commit=False) as db:
        return db.scalar(select(Device).where(Device.fingerprint == fingerprint))


def check_office(headers) -> gate.Decision:
    return gate.decide(headers, config, find_device)


@dataclass(frozen=True)
class Who:
    user: User
    session: StaffSession
    device: Device
    ip: str

    def log(self, action: str, decision: str, reason: str, student_id: uuid.UUID | None = None, **details) -> None:
        audit.write(action, decision, reason, ip=self.ip, user_id=self.user.id, device_id=self.device.id,
                    session_id=self.session.id, student_id=student_id, details=details)
        for watch in log_watchers:
            watch(self, action, decision, reason)


def office(request: Request) -> gate.Decision:
    """The device and network check, repeated here so that Nginx is not the only thing enforcing it."""
    decision = check_office(request.headers)
    if not decision.allowed:
        audit.write("gate", "refused", gate.REASONS[decision.reason], ip=decision.ip,
                    device_id=decision.device.id if decision.device else None,
                    details={"path": redact.redact(request.url.path)[0]})
        raise HTTPException(403, gate.REASONS[decision.reason])
    if request.method not in ("GET", "HEAD") and not same_origin(request.headers):
        raise HTTPException(403, "This request came from another site.")
    return decision


def same_origin(headers) -> bool:
    return headers.get("origin") == f"https://{headers.get('host')}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_session(token: str | None, decision: gate.Decision) -> StaffSession:
    with Session(engine, expire_on_commit=False) as db:
        session = db.scalar(select(StaffSession).where(StaffSession.token_hash == token_hash(token or "")))
    if not session or session.ended_at or session.expires_at < now() or not session.user.active:
        raise HTTPException(401, "Please sign in.")
    if session.device_id != decision.device.id:
        audit.write("session", "refused", "This sign-in belongs to another device.", ip=decision.ip, user_id=session.user_id,
                    device_id=decision.device.id, session_id=session.id)
        raise HTTPException(401, "Please sign in.")
    if session.locked_at:
        raise HTTPException(423, "Your session is locked. A manager must unlock it.")
    return session


def check_socket(headers, token: str | None) -> StaffSession:
    decision = check_office(headers)
    if not decision.allowed or not same_origin(headers):
        raise HTTPException(403, "Refused")
    return find_session(token, decision)


def signed_in(request: Request, decision: gate.Decision = Depends(office)) -> Who:
    session = find_session(request.cookies.get(COOKIE), decision)
    return Who(session.user, session, session.device, decision.ip)


def role(*allowed: str):
    def check(request: Request, who: Who = Depends(signed_in)) -> Who:
        if who.user.role not in allowed:
            who.log("role", "refused", "This action needs a different role.", route=request.scope["route"].path)
            raise HTTPException(403, "Your role can't do this.")
        return who
    return Depends(check)


# ---------- which students ----------

def visible_students(who: Who):
    """The one place that decides which students a person may see. Every student query starts here."""
    query = select(Student).where(Student.merged_into.is_(None))
    if who.user.role == "manager":
        return query
    current = exists().where(Assignment.student_id == Student.id, Assignment.ended_at.is_(None))
    if who.user.role == "team_lead":  # Leads nobody has yet belong to no team, so every team lead can pick them up.
        return query.where(current.where(Assignment.user_id == User.id, User.team_id == who.user.team_id) | ~current)
    return query.where(current.where(Assignment.user_id == who.user.id))


def owner_of(db: Session, student_id: uuid.UUID) -> User | None:
    return db.scalar(select(User).join(Assignment, Assignment.user_id == User.id)
                     .where(Assignment.student_id == student_id, Assignment.ended_at.is_(None)))


def lead_changed(db: Session, student_id: uuid.UUID, new: bool = False, also: User | None = None, inbound: bool = False) -> None:
    """Tells the screens of everyone who may see this student to read again. Call it after the change is saved.
    `also` is someone who has just lost the student, so it leaves their list too."""
    owner = owner_of(db, student_id)
    news = {"type": "leads", "student": str(student_id), "new": new}
    if inbound and not new:
        news["wrote"] = db.get(Student, student_id).name  # Only people who may open this student get this.
    for socket, session in list(live.sockets.items()):
        user = session.user
        if (user.role == "manager" or (owner and user.id == owner.id)
                or (user.role == "team_lead" and (not owner or owner.team_id == user.team_id))):
            live._run(live._send(socket, news))
        elif also and (user.id == also.id or (user.role == "team_lead" and user.team_id == also.team_id)):
            live._run(live._send(socket, {"type": "leads"}))
    for watch in lead_watchers:
        watch(student_id)


def get_student(db: Session, who: Who, raw_id: str, action: str) -> Student:
    """Returns a permitted student, or the same refusal for missing, malformed and unassigned ones."""
    try:
        student_id = uuid.UUID(raw_id)
    except ValueError:
        student_id = None
    student = db.scalar(visible_students(who).where(Student.id == student_id)) if student_id else None
    if not student:
        who.log(action, "refused", "Not assigned to this person.", student_id)
        raise HTTPException(403, NOT_AVAILABLE)
    return student
