"""The CRM process. It never holds the vault key or the vault database password."""

import asyncio
import datetime as dt
import html
import secrets
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Literal

import uvicorn
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import ai, calls, cost, gate, intake, messages, redact, risk, safe_errors, settings, students, workspace
from .core import COOKIE, Who, audit, check_office, check_socket, config, describe, engine, live, names, office, role, signed_in, token_hash
from .models import AuditEvent, Device, StaffSession, User, now
from .students import Reason

SESSION_HOURS = 10
MAX_FAILED_SIGN_INS = 8  # per device, in 10 minutes

@asynccontextmanager
async def lifespan(_: FastAPI):
    threading.Thread(target=messages.watch_mail, daemon=True).start()
    ai.start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
safe_errors.install(app)
app.include_router(intake.router)
app.include_router(messages.router)
app.include_router(calls.router)
app.include_router(students.router)
app.include_router(ai.router)
app.include_router(workspace.router)
app.include_router(risk.router)
app.include_router(cost.router)
hasher = PasswordHasher()
NOBODY = hasher.hash(secrets.token_hex(16))  # Checked for unknown usernames, so both cases take the same time.


@app.middleware("http")
async def never_cache(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------- the gate ----------

@app.get("/internal/gate")
def check_gate(request: Request) -> Response:
    return Response(status_code=204 if check_office(request.headers).allowed else 403)


@app.get("/internal/refused")
def refused(request: Request) -> HTMLResponse:
    decision = check_office(request.headers)
    # "ok" here means the gate itself failed, so still refuse.
    reason = gate.REASONS[decision.reason] if not decision.allowed else "The office check is unavailable. Try again."
    if decision.reason == "pending_device" and not decision.device:
        with Session(engine) as db:
            db.add(Device(name=gate.certificate_name(decision.certificate), fingerprint=gate.fingerprint(decision.certificate)))
            db.commit()
    path = redact.redact(request.headers.get("x-edge-path", ""))[0][:200]
    audit.write("gate", "refused", reason, ip=decision.ip, device_id=decision.device.id if decision.device else None,
                details={"path": path})
    page = REFUSED.replace("{reason}", html.escape(reason)).replace("{ip}", html.escape(decision.ip))
    return HTMLResponse(page, status_code=403)


# ---------- signing in ----------

class SignIn(BaseModel):
    username: str
    password: str


def person(who_user: User, device: Device) -> dict:
    return {"name": who_user.name, "role": who_user.role, "device": device.name}


@app.post("/api/login")
def login(body: SignIn, response: Response, decision: gate.Decision = Depends(office)) -> dict:
    device = decision.device

    def refuse(status: int, why: str, message: str, user: User | None = None, action: str = "login"):
        audit.write(action, "refused", why, ip=decision.ip, device_id=device.id, user_id=user.id if user else None)
        raise HTTPException(status, message)

    with Session(engine, expire_on_commit=False) as db:
        failures = db.scalar(select(func.count()).where(
            AuditEvent.action == "login", AuditEvent.decision == "refused", AuditEvent.device_id == device.id,
            AuditEvent.at > now() - dt.timedelta(minutes=10)))
        if failures >= MAX_FAILED_SIGN_INS:
            refuse(429, "Too many failed sign-ins on this device.", "Too many attempts. Wait 10 minutes.", action="login_limit")
        user = db.scalar(select(User).where(User.username == body.username.strip().lower(), User.active))
        try:
            hasher.verify(user.password_hash if user else NOBODY, body.password)
        except VerifyMismatchError:
            user_known, user = user, None
            refuse(401, "Wrong username or password.", "Wrong username or password.", user_known)
        if db.scalar(select(StaffSession.id).where(StaffSession.user_id == user.id, StaffSession.locked_at.is_not(None))):
            refuse(423, "This person's session is locked.", "Your session is locked. A manager must unlock it.", user, "login_locked")
        token = secrets.token_urlsafe(32)
        session = StaffSession(token_hash=token_hash(token), user_id=user.id, device_id=device.id,
                               expires_at=now() + dt.timedelta(hours=SESSION_HOURS))
        db.add(session)
        db.commit()
        audit.write("login", "allowed", "Signed in.", ip=decision.ip, device_id=device.id, user_id=user.id, session_id=session.id)
    response.set_cookie(COOKIE, token, max_age=SESSION_HOURS * 3600, path="/", secure=True, httponly=True, samesite="strict")
    return person(user, device)


@app.post("/api/logout")
def logout(response: Response, who: Who = Depends(signed_in)) -> dict:
    with Session(engine) as db:
        db.execute(update(StaffSession).where(StaffSession.id == who.session.id).values(ended_at=now()))
        db.commit()
    who.log("logout", "allowed", "Signed out.")
    live.close("Signed out.", id=who.session.id)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return {"ok": True}


@app.get("/api/me")
def me(who: Who = Depends(signed_in)) -> dict:
    return person(who.user, who.device)


@app.websocket("/api/live")
async def live_updates(socket: WebSocket) -> None:
    check = (check_socket, socket.headers, socket.cookies.get(COOKIE))
    try:
        session = await asyncio.to_thread(*check)
    except HTTPException:
        return await socket.close(4401)
    await socket.accept()
    live.loop = asyncio.get_running_loop()
    live.lists_changed()  # The team screen shows who is here. Not sent to this socket itself.
    live.sockets[socket] = session
    try:
        # Look again after registering: a lock that landed in between would have found no socket to close.
        await asyncio.to_thread(*check)
        async with asyncio.timeout((session.expires_at - now()).total_seconds()):
            while True:
                await socket.receive_text()
    except (HTTPException, TimeoutError):
        await live._close(socket, "Please sign in again.")
    except WebSocketDisconnect:
        pass
    finally:
        live.sockets.pop(socket, None)
        live.lists_changed()


# ---------- audit ----------

@app.get("/api/audit")
def read_audit(before: int | None = None, who: Who = Depends(signed_in)) -> list[dict]:
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(50)
    if before:
        query = query.where(AuditEvent.id < before)
    if who.user.role == "team_lead":
        query = query.where(AuditEvent.user_id.in_(select(User.id).where(User.team_id == who.user.team_id)))
    elif who.user.role == "counsellor":
        query = query.where(AuditEvent.user_id == who.user.id)
    if who.user.role != "manager":
        # These rows would tell the person that a student hidden from them exists.
        query = query.where(AuditEvent.action != "student.search")
    with Session(engine) as db:
        lookup = names(db)
        return [describe(e, *lookup) for e in db.scalars(query)]


@app.post("/api/audit/verify")
def verify_audit(who: Who = role("manager")) -> dict:
    result = audit.verify()
    who.log("audit.verify", "allowed", "The log is intact." if result["ok"] else f"Row {result['broken_row']} is broken.")
    return result


# ---------- devices and sessions ----------

@app.get("/api/devices")
def list_devices(who: Who = role("manager")) -> list[dict]:
    with Session(engine) as db:
        return [{"id": str(d.id), "name": d.name, "status": d.status, "fingerprint": d.fingerprint[:16], "this_device": d.id == who.device.id}
                for d in db.scalars(select(Device).order_by(Device.created_at))]


@app.post("/api/devices/{device_id}/{decision}")
def decide_device(device_id: uuid.UUID, decision: Literal["approve", "revoke"], who: Who = role("manager")) -> dict:
    status = {"approve": "approved", "revoke": "revoked"}[decision]
    if device_id == who.device.id:
        raise HTTPException(409, "You can't change the device you are using now.")
    with Session(engine) as db:
        device = db.get(Device, device_id)
        if not device:
            raise HTTPException(404, "No such device.")
        device.status, device.decided_by = status, who.user.id
        who.log(f"device.{decision}", "allowed", f"{device.name} {status}.", target=str(device_id))
        db.commit()
    live.lists_changed()
    if status == "revoked":
        live.close("A manager revoked this device.", device_id=device_id)
        calls.end_calls_of(select(StaffSession.user_id).where(StaffSession.device_id == device_id, StaffSession.ended_at.is_(None)))
    return {"id": str(device_id), "status": status}


@app.get("/api/sessions")
def list_sessions(who: Who = role("manager")) -> list[dict]:
    with Session(engine) as db:
        rows = db.scalars(select(StaffSession).where(
            (StaffSession.locked_at.is_not(None)) | (StaffSession.ended_at.is_(None) & (StaffSession.expires_at > now())))
            .order_by(StaffSession.created_at.desc())).all()
        return [{"id": str(s.id), "staff": s.user.name, "role": s.user.role, "device": s.device.name, "since": s.created_at.isoformat(),
                 "locked": s.lock_reason if s.locked_at else None, "this_session": s.id == who.session.id} for s in rows]


class WithReason(BaseModel):
    reason: Reason


@app.post("/api/sessions/{session_id}/{change}")
def change_session(session_id: uuid.UUID, change: Literal["lock", "unlock"], body: WithReason, who: Who = role("manager")) -> dict:
    reason = redact.redact(body.reason)[0]
    with Session(engine) as db:
        session = db.get(StaffSession, session_id)
        if not session:
            raise HTTPException(404, "No such session.")
        user_id = session.user_id
        if user_id == who.user.id:
            raise HTTPException(409, "You can't lock or unlock yourself.")
        who.log(f"session.{change}", "allowed", reason, session=str(session_id))
        # Applies to all of this person's open sessions, or a second browser would get round the lock.
        db.execute(update(StaffSession).where(StaffSession.user_id == user_id, StaffSession.ended_at.is_(None))
                   .values(locked_at=now() if change == "lock" else None, lock_reason=reason if change == "lock" else None))
        if change == "unlock":
            risk.close_alerts(db, user_id, who.user.id, reason)
        db.commit()
    live.lists_changed()
    if change == "lock":
        live.close("A manager locked this session.", user_id=user_id)
        calls.end_calls_of([user_id])
    return {"ok": True}


@app.get("/health")
def health() -> dict:
    return {"ok": True}


REFUSED = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>EduCRM: access refused</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#faf7f1;color:#1d1c1a;font:16px/1.6 "Segoe UI",system-ui,sans-serif}
main{max-width:34rem;padding:2rem}
.tag{display:inline-block;border:1px solid #a32a22;color:#a32a22;padding:.1rem .6rem;font-weight:600}
h1{font-size:2rem;line-height:1.2;margin:1rem 0 .5rem}
dl{border-top:1px solid #d9d3c7;margin-top:1.5rem;padding-top:1rem;display:grid;grid-template-columns:auto 1fr;gap:.25rem 1rem}
dt{color:#5d594f}dd{margin:0;font-variant-numeric:tabular-nums}
</style></head><body><main>
<span class="tag">Blocked</span>
<h1>This device can't open EduCRM</h1>
<p>{reason}</p>
<p>Student records open only on registered office devices, on the office network. This attempt has been recorded.</p>
<dl><dt>Your address</dt><dd>{ip}</dd><dt>What to do</dt><dd>Ask your admissions manager to register this device.</dd></dl>
</main></body></html>"""


if __name__ == "__main__":
    redact.set_up_logging()
    # No access log: query strings can carry tokens.
    uvicorn.run(app, host="127.0.0.1", port=settings.API_PORT, access_log=False, proxy_headers=False,
                server_header=False, log_config=None)
