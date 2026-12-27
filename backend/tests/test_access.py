"""Devices, sign-in, sessions, roles and which students a person may see."""

import uuid

import pytest
from conftest import Desk, connect, last_audit, sql, student_of
from starlette.websockets import WebSocketDisconnect

ROLES = {"counsellor": "priya", "team_lead": "arjun", "manager": "meera"}


# ---------- devices ----------

@pytest.mark.parametrize("change, reason", [
    ({"x-edge-verify": "NONE", "x-edge-cert": ""}, "unregistered browser"),
    ({"x-edge-ip": "203.0.113.7"}, "not on the office network"),
    ({"x-edge-verify": "FAILED:unable to verify"}, "not issued by this office"),
    ({"x-edge-secret": "guess"}, "did not come through the office entrance"),
])
def test_refused_even_with_a_valid_session_and_audited(desk, change, reason):
    browser = desk.sign_in("priya")
    assert browser.get("/api/me").status_code == 200
    reply = browser.get("/api/me", headers=change)
    assert reply.status_code == 403 and reason in reply.text
    decision, why, *_ = last_audit("gate")
    assert decision == "refused" and reason in why


def test_revoked_device_with_a_valid_session_is_refused_and_audited(desk):
    browser, manager = desk.sign_in("priya"), Desk("boss").sign_in("meera")
    assert manager.post(f"/api/devices/{desk.id}/revoke").status_code == 200
    assert browser.get("/api/me").status_code == 403
    assert last_audit("gate")[:2] == ("refused", "A manager has revoked this device.")
    assert manager.post(f"/api/devices/{desk.id}/approve").status_code == 200
    assert browser.get("/api/me").status_code == 200


def test_new_office_certificate_waits_for_approval():
    new = Desk("new-desk", status=None)
    browser = new.browser()
    for _ in range(2):  # Asking twice must not list it twice.
        assert "waiting for a manager" in browser.get("/internal/refused").text
    manager = Desk("boss").sign_in("meera")
    waiting = [d for d in manager.get("/api/devices").json() if d["name"] == "new-desk"]
    assert [d["status"] for d in waiting] == ["pending"]
    manager.post(f"/api/devices/{waiting[0]['id']}/approve")
    assert browser.get("/internal/gate").status_code == 204


def test_manager_cannot_revoke_the_device_in_use(desk):
    assert desk.sign_in("meera").post(f"/api/devices/{desk.id}/revoke").status_code == 409


# ---------- sign-in and sessions ----------

def test_cookie_is_locked_down(desk):
    from conftest import PASSWORD
    cookie = desk.browser().post("/api/login", json={"username": "priya", "password": PASSWORD}).headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("__host-educrm=", "httponly", "secure", "samesite=strict", "path=/"))


def test_wrong_password_and_unknown_user_look_the_same_and_repeats_are_stopped(desk):
    browser = desk.browser()
    replies = [browser.post("/api/login", json={"username": u, "password": "no"}) for u in ["priya", "nobody"] * 4]
    assert {(r.status_code, r.text) for r in replies} == {(401, '{"detail":"Wrong username or password."}')}
    from conftest import PASSWORD
    assert browser.post("/api/login", json={"username": "priya", "password": PASSWORD}).status_code == 429


def test_nothing_works_without_signing_in(desk):
    browser = desk.browser()
    assert browser.get("/api/me").status_code == 401
    assert browser.post("/api/students/search", json={}).status_code == 401
    assert browser.get("/api/export").status_code == 401


def test_session_copied_to_another_device_is_refused_and_audited(desk):
    thief = Desk("other").browser()
    thief.cookies = desk.sign_in("priya").cookies
    assert thief.get("/api/me").status_code == 401
    assert last_audit("session")[:2] == ("refused", "This sign-in belongs to another device.")


def test_sign_out_and_expiry_end_the_session(desk):
    browser = desk.sign_in("priya")
    stolen = dict(browser.cookies)
    assert browser.post("/api/logout").status_code == 200
    browser.cookies = stolen
    assert browser.get("/api/me").status_code == 401
    browser = desk.sign_in("priya")
    sql("UPDATE crm.sessions SET expires_at = now() WHERE device_id = %s", desk.id)
    assert browser.get("/api/me").status_code == 401


def test_lock_holds_until_a_manager_unlocks_it(desk):
    from conftest import PASSWORD
    first, second, manager = desk.sign_in("rohan"), Desk("second").sign_in("rohan"), Desk("boss").sign_in("meera")
    session = next(s for s in manager.get("/api/sessions").json() if s["staff"] == "Rohan Das")
    assert manager.post(f"/api/sessions/{session['id']}/lock", json={"reason": ""}).status_code == 422
    assert manager.post(f"/api/sessions/{session['id']}/lock", json={"reason": "Needs review"}).status_code == 200
    assert first.get("/api/me").status_code == second.get("/api/me").status_code == 423
    again = desk.browser().post("/api/login", json={"username": "rohan", "password": PASSWORD})
    assert again.status_code == 423, "signing in again must not get round a lock"
    assert manager.post(f"/api/sessions/{session['id']}/unlock", json={"reason": "Checked with Rohan"}).status_code == 200
    assert first.get("/api/me").status_code == 200


def test_manager_cannot_lock_themselves_out(desk):
    manager = desk.sign_in("meera")
    mine = next(s for s in manager.get("/api/sessions").json() if s["this_session"])
    assert manager.post(f"/api/sessions/{mine['id']}/lock", json={"reason": "By mistake"}).status_code == 409


def test_requests_from_another_site_are_refused(desk):
    browser = desk.sign_in("meera")
    for origin in ("https://evil.example", ""):
        assert browser.post("/api/audit/verify", headers={"origin": origin}).status_code == 403


# ---------- live connection ----------

def test_locking_and_revoking_close_open_connections(desk):
    manager = Desk("boss").sign_in("meera")
    with connect(desk.sign_in("sana")) as socket:
        session = next(s for s in manager.get("/api/sessions").json() if s["staff"] == "Sana Khan")
        manager.post(f"/api/sessions/{session['id']}/lock", json={"reason": "Needs review"})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4403
    manager.post(f"/api/sessions/{session['id']}/unlock", json={"reason": "All fine"})
    with connect(desk.sign_in("sana")) as socket:
        manager.post(f"/api/devices/{desk.id}/revoke")
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()


def test_refusals_reach_the_manager_live(desk):
    with connect(Desk("boss").sign_in("meera")) as socket:
        desk.browser().get("/internal/refused", headers={"x-edge-verify": "NONE"})
        event = socket.receive_json()["event"]
        assert event["decision"] == "refused" and "unregistered browser" in event["reason"]


def test_manager_hears_about_sign_ins_and_counsellors_do_not(desk):
    other = Desk("other")
    with connect(Desk("boss").sign_in("meera")) as manager, connect(desk.sign_in("priya")) as priya:
        assert manager.receive_json() == {"type": "changed"}  # Priya's screen connected.
        other.sign_in("neha")
        assert manager.receive_json() == {"type": "changed"}
        session = next(s for s in Desk("boss2").sign_in("meera").get("/api/sessions").json() if s["staff"] == "Priya Singh")
        Desk("boss3").sign_in("meera").post(f"/api/sessions/{session['id']}/lock", json={"reason": "Needs review"})
        with pytest.raises(WebSocketDisconnect):  # The first thing Priya ever receives is the lock.
            priya.receive_json()
    Desk("boss4").sign_in("meera").post(f"/api/sessions/{session['id']}/unlock", json={"reason": "All fine"})


@pytest.mark.parametrize("change", [{"origin": "https://evil.example"}, {"x-edge-verify": "NONE"}, {"cookie": ""}])
def test_live_connection_has_the_same_checks(desk, change):
    browser = desk.sign_in("meera")
    with connect(browser):
        pass  # Works untouched, so the refusal below is caused by the change.
    with pytest.raises(WebSocketDisconnect), connect(browser, **change):
        pass


# ---------- roles and students ----------

@pytest.mark.parametrize("route, body, allowed", [
    (("GET", "/api/devices"), None, {"manager"}),
    (("POST", f"/api/devices/{uuid.uuid4()}/approve"), None, {"manager"}),
    (("POST", f"/api/devices/{uuid.uuid4()}/revoke"), None, {"manager"}),
    (("GET", "/api/sessions"), None, {"manager"}),
    (("POST", f"/api/sessions/{uuid.uuid4()}/lock"), {"reason": "Needs review"}, {"manager"}),
    (("POST", f"/api/sessions/{uuid.uuid4()}/unlock"), {"reason": "Checked it"}, {"manager"}),
    (("POST", "/api/audit/verify"), None, {"manager"}),
    (("GET", "/api/counsellors"), None, {"manager", "team_lead"}),
    (("GET", "/api/audit"), None, {"manager", "team_lead", "counsellor"}),
])
def test_role_table(desk, route, body, allowed):
    for role, username in ROLES.items():
        status = desk.sign_in(username).request(*route, json=body).status_code
        assert (status != 403) == (role in allowed), (role, status)


@pytest.mark.parametrize("username", ROLES.values())
@pytest.mark.parametrize("route", [("GET", "/api/export"), ("POST", "/api/export"), ("GET", "/api/students/export"), ("POST", "/api/students/export")])
def test_export_is_refused_for_every_role_and_audited(desk, username, route):
    before = sql("SELECT count(*) FROM crm.audit_events WHERE action = 'export'")[0][0]
    assert desk.sign_in(username).request(*route).status_code == 403
    assert sql("SELECT count(*) FROM crm.audit_events WHERE action = 'export' AND decision = 'refused'")[0][0] == before + 1


def everyone(browser) -> set[str]:
    first = browser.post("/api/students/search", json={}).json()
    pages = [browser.post("/api/students/search", json={"page": n + 1}).json()["students"] for n in range(first["pages"])]
    assert all(len(p) <= 25 for p in pages)
    ids = [s["id"] for p in pages for s in p]
    assert len(ids) == len(set(ids)) == first["total"]
    return set(ids)


def test_each_role_lists_only_its_own_students(desk):
    counsellor, lead, manager = (everyone(desk.sign_in(u)) for u in ROLES.values())
    assert counsellor < lead < manager and len(manager) == 150
    other_team = {str(r[0]) for r in sql("""SELECT student_id FROM crm.assignments a JOIN crm.users u ON u.id = a.user_id
                                             JOIN crm.teams t ON t.id = u.team_id WHERE t.name = 'South' AND ended_at IS NULL""")}
    assert other_team and not lead & other_team


def test_guessing_an_id_reveals_nothing_and_is_audited(desk):
    browser, hidden = desk.sign_in("priya"), student_of("karan")
    replies = [browser.get(f"/api/students/{i}") for i in (hidden, uuid.uuid4(), "not-an-id")]
    assert {(r.status_code, r.text) for r in replies} == {(403, '{"detail":"This student isn\'t available to you."}')}
    browser.get(f"/api/students/{hidden}")
    assert last_audit("student.view")[0::2] == ("refused", hidden)
    for path, body in (("contacts", {"kind": "phone", "value": "+91 00000 99999"}), ("reassign", {"user_id": hidden, "reason": "Trying"})):
        assert browser.post(f"/api/students/{hidden}/{path}", json=body).status_code == 403


def test_searching_for_a_hidden_student_reveals_nothing_and_is_audited(desk):
    name = sql("SELECT name FROM crm.students WHERE id = %s", student_of("karan"))[0][0]
    browser = desk.sign_in("priya")
    assert browser.post("/api/students/search", json={"name": name}).json()["total"] == 0
    assert last_audit("student.search")[0] == "refused"
    assert not [e for e in browser.get("/api/audit").json() if e["action"] == "student.search"], "own activity would reveal it"


def test_every_view_is_logged(desk):
    browser, mine = desk.sign_in("priya"), student_of("priya")
    assert browser.get(f"/api/students/{mine}").status_code == 200
    assert last_audit("student.view")[0::2] == ("allowed", mine)
    shown = {s["id"] for s in browser.post("/api/students/search", json={}).json()["students"]}
    assert set(sql("SELECT details FROM crm.audit_events WHERE action = 'student.list' ORDER BY id DESC LIMIT 1")[0][0]["student_ids"]) == shown


def test_reassigning_stays_in_the_team_and_moves_access(desk):
    student, lead, priya = student_of("vikram"), desk.sign_in("arjun"), desk.sign_in("priya")
    assert priya.get(f"/api/students/{student}").status_code == 403
    people = {c["name"]: c["id"] for c in lead.get("/api/counsellors").json()}
    assert "Priya Singh" in people and "Karan Bose" not in people
    outsider = str(sql("SELECT id FROM crm.users WHERE username = 'karan'")[0][0])
    assert lead.post(f"/api/students/{student}/reassign", json={"user_id": outsider, "reason": "Wrong team"}).status_code == 403
    assert lead.post(f"/api/students/{student}/reassign", json={"user_id": people["Priya Singh"], "reason": ""}).status_code == 422
    assert lead.post(f"/api/students/{student}/reassign", json={"user_id": people["Priya Singh"], "reason": "Vikram is away"}).status_code == 200
    assert priya.get(f"/api/students/{student}").status_code == 200
    assert desk.sign_in("vikram").get(f"/api/students/{student}").status_code == 403


def test_audit_view_follows_the_role_table(desk):
    desk.sign_in("karan")
    staff = {u: {e["staff"] for e in desk.sign_in(u).get("/api/audit").json()} for u in ROLES.values()}
    assert staff["priya"] == {"Priya Singh"}
    assert "Karan Bose" not in staff["arjun"] and "Karan Bose" in staff["meera"]
