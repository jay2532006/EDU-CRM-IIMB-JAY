"""The recovery queue, briefs, promises that become tasks, and the risk rules."""

import datetime as dt
import json
import time
import uuid

import httpx
import pytest
from conftest import Desk, connect, last_audit, sql, student_of
from starlette.testclient import TestClient

from educrm import ai, api, broker, core, gemini, risk, when
from educrm.adapters import LiveKit

public = TestClient(api.app, base_url="https://public")
numbers = iter(range(40000, 50000))
IST = when.IST


@pytest.fixture
def priya(desk):
    return desk.sign_in("priya")


@pytest.fixture
def meera():
    return Desk(f"boss-{uuid.uuid4().hex[:6]}").sign_in("meera")


def find(name: str) -> str:
    return str(sql("SELECT id FROM crm.students WHERE name = %s ORDER BY created_at DESC LIMIT 1", name)[0][0])


def new_lead(name="Queue Test", owner="priya", **changes) -> str:
    n = next(numbers)
    body = {"key": str(uuid.uuid4()), "name": name, "course": "B.Tech CSE", "language": "Hindi", "phone": f"+91 00000 {n}", "email": f"q{n}@example.com",
            "message": "Is there a hostel?", "consent": ["whatsapp", "sms", "email", "call"], "is_minor": False} | changes
    assert public.post("/api/public/enquiry", json=body).status_code == 200
    student = str(sql("SELECT student_id FROM crm.communication_events WHERE provider_event_id = %s", body["key"])[0][0])
    sql("UPDATE crm.assignments SET user_id = (SELECT id FROM crm.users WHERE username = %s) WHERE student_id = %s", owner, student)
    return student


def age(student: str, hours: int) -> None:
    sql("UPDATE crm.communication_events SET at = at - make_interval(hours => %s) WHERE student_id = %s", hours, student)


def in_queue(browser, student: str) -> dict | None:
    return next((i for i in browser.get("/api/recovery").json()["items"] if i["id"] == student), None)


def send(browser, student: str, text: str, channel="whatsapp"):
    return browser.post(f"/api/students/{student}/messages", json={"channel": channel, "text": text})


# ---------- dates, decided by code ----------

@pytest.mark.parametrize("said, text, due", [
    ("2026-12-27 17:20", "I'll call you tomorrow at 4 PM", "2026-12-28 16:00"),
    ("2026-12-27 17:20", "tomorrow at 4", "2026-12-28 16:00"),
    ("2026-12-27 23:50", "I will call tomorrow at 4", "2026-12-28 16:00"),  # Late at night in India, still the 27th.
    ("2026-12-28 00:10", "I will call tomorrow at 4", "2026-12-29 16:00"),  # Past midnight in India, still the 27th in UTC.
    ("2026-12-31 23:59", "tomorrow at 10:30", "2027-01-01 10:30"),
    ("2026-12-27 17:20", "I'll call at 6", "2026-12-27 18:00"),
    ("2026-12-27 17:20", "I'll call at 4", "2026-12-28 16:00"),
    ("2026-12-27 17:20", "on Monday at 11", "2026-12-28 11:00"),
    ("2026-12-27 17:20", "by 9 am on 30 December", "2026-12-30 09:00"),
    ("2026-12-27 17:20", "by 5 January", "2027-01-05 10:00"),
    ("2026-12-27 17:20", "day after tomorrow in the evening", "2026-12-29 18:00"),
    ("2026-12-27 17:20", "in two hours", "2026-12-27 19:20"),
    ("2026-12-27 17:20", "at 16:30 tomorrow", "2026-12-28 16:30"),
    ("2026-12-27 17:20", "The fee is due at 45 days", None),
    ("2026-12-27 17:20", "I will remind you a week before.", None)])
def test_times_in_words(said, text, due):
    at = dt.datetime.fromisoformat(said).replace(tzinfo=IST).astimezone(dt.timezone.utc)
    found = when.resolve(text, at)
    assert (found and found.astimezone(IST).strftime("%Y-%m-%d %H:%M")) == due


def test_promises_are_found_and_named():
    text = "Yes, it is open. I'll call you tomorrow at 4 PM about the scholarship. I can see your form."
    assert when.promises(text) == ["I'll call you tomorrow at 4 PM about the scholarship."]
    assert when.task_from(when.promises(text)[0]) == "Call about the scholarship"
    assert when.promises("Will you call me tomorrow?") == []


# ---------- the queue ----------

def test_exactly_three_leads_are_about_to_be_lost(priya, meera):
    queue = priya.get("/api/recovery").json()
    assert [(i["name"], i["points"]) for i in queue["items"] if i["at_risk"]] == [("Rahul Sharma", 55), ("Ananya Verma", 35), ("Riya Patel", 30)]
    assert [r["points"] for r in queue["items"][0]["reasons"]] == [30, 25] and [r["points"] for r in queue["items"][1]["reasons"]] == [20, 15]
    assert queue["at_risk"] == meera.get("/api/recovery").json()["at_risk"] == 3
    assert Desk("other").sign_in("aditya").get("/api/recovery").json()["at_risk"] == 0


def test_a_new_enquiry_is_listed_at_once_but_is_not_yet_at_risk(priya):
    student = new_lead()
    assert (in_queue(priya, student)["points"], in_queue(priya, student)["at_risk"]) == (30, False)
    age(student, 2)
    assert in_queue(priya, student)["at_risk"] and "2 hours ago" in in_queue(priya, student)["reasons"][0]["text"]


def test_recovering_a_lead_takes_it_off_the_queue_and_counts_it(priya):
    student = new_lead("Farah Test")
    age(student, 30)
    before = priya.get("/api/recovery").json()["recovered_today"]
    draft = priya.get(f"/api/students/{student}/draft").json()
    assert draft == {"channel": "webchat", "text": "Hello Farah, thank you for your message. You asked about the hostel. When is a good time to talk today?"}
    assert in_queue(priya, student), "a draft sends nothing"
    assert send(priya, student, draft["text"], draft["channel"]).status_code == 200
    assert in_queue(priya, student) is None and priya.get("/api/recovery").json()["recovered_today"] == before + 1
    send(priya, student, "One more thing")
    assert priya.get("/api/recovery").json()["recovered_today"] == before + 1


def test_a_blocked_message_recovers_nobody(priya):
    student = new_lead()
    age(student, 5)
    before = priya.get("/api/recovery").json()["recovered_today"]
    assert send(priya, student, "Hello", "email").json()["status"] == "blocked"
    assert [r["points"] for r in in_queue(priya, student)["reasons"]] == [30, 10]
    assert priya.get("/api/recovery").json()["recovered_today"] == before


def test_deadline_and_unfinished_form_stay_quiet_for_a_day_after_contact(priya):
    student = new_lead()
    sql("UPDATE crm.leads SET application = 'incomplete', deadline = current_date + 3 WHERE student_id = %s", student)
    assert in_queue(priya, student)["points"] == 65
    assert "closes on" in priya.get(f"/api/students/{student}/draft").json()["text"]
    send(priya, student, "Hello")
    assert in_queue(priya, student) is None
    age(student, 25)
    assert in_queue(priya, student)["points"] == 35
    sql("UPDATE crm.leads SET stage = 'Lost' WHERE student_id = %s", student)
    assert in_queue(priya, student) is None


def test_the_draft_uses_a_channel_that_is_allowed_and_works(priya):
    student = new_lead()
    priya.post(f"/api/students/{student}/consent", json={"channel": "webchat", "granted": False})
    assert priya.get(f"/api/students/{student}/draft").json()["channel"] == "whatsapp"
    priya.post(f"/api/students/{student}/consent", json={"channel": "whatsapp", "granted": False})
    assert priya.get(f"/api/students/{student}/draft").json()["channel"] == "email"
    send(priya, student, "Hello", "email")  # Blocked: not a test recipient.
    assert priya.get(f"/api/students/{student}/draft").json()["channel"] == "sms"


# ---------- promise to task ----------

def test_a_promise_becomes_a_task(priya):
    student = new_lead()
    send(priya, student, "I'll call you tomorrow at 4 about the hostel.")
    promise = priya.get(f"/api/students/{student}/brief").json()["promises"][0]
    tomorrow = (dt.datetime.now(IST) + dt.timedelta(days=1)).replace(hour=16, minute=0, second=0, microsecond=0)
    assert (promise["what"], dt.datetime.fromisoformat(promise["due_at"]), promise["task"]) == ("Call about the hostel", tomorrow, None)
    path = f"/api/students/{student}/followups"
    task = {"what": promise["what"], "due_at": promise["due_at"], "source": promise["event"]}
    assert priya.post(path, json=task).status_code == 200
    assert priya.post(path, json=task).status_code == 409
    assert priya.get(f"/api/students/{student}/brief").json()["promises"][0]["task"] == {"due_at": promise["due_at"], "done": False} | {
        "due_at": priya.get(f"/api/students/{student}").json()["followups"][0]["due_at"]}
    saved = next(f for f in priya.get("/api/followups").json()["items"] if f["student"] == student)
    assert saved["promised"] and not saved["overdue"]
    # Late: the lead is back in the queue. Done: it is not.
    sql("UPDATE crm.communication_events SET at = at - interval '2 days' WHERE student_id = %s", student)
    sql("UPDATE crm.followups SET due_at = now() - interval '1 hour' WHERE student_id = %s", student)
    assert [r["points"] for r in in_queue(priya, student)["reasons"]] == [25]
    assert priya.post(f"{path}/{saved['id']}", json={}).status_code == 200
    assert in_queue(priya, student) is None and priya.post(f"{path}/{saved['id']}", json={}).status_code == 409


def test_tasks_reject_the_past_and_other_students(priya):
    student, other = new_lead(), student_of("aditya")
    soon = (dt.datetime.now(IST) + dt.timedelta(hours=3)).isoformat()
    foreign = str(sql("SELECT id FROM crm.communication_events WHERE student_id = %s LIMIT 1", other)[0][0])
    path = f"/api/students/{student}/followups"
    assert priya.post(path, json={"what": "Call", "due_at": "2020-01-01T10:00:00+05:30"}).status_code == 422
    assert priya.post(path, json={"what": "Call", "due_at": soon, "source": foreign}).status_code == 422
    assert priya.post(f"/api/students/{other}/followups", json={"what": "Call", "due_at": soon}).status_code == 403
    assert priya.post(path, json={"what": "Call 98765 43210", "due_at": soon}).status_code == 200
    assert priya.get(f"/api/students/{student}").json()["followups"][0]["what"] == "Call [contact hidden]"
    theirs = sql("SELECT id FROM crm.followups WHERE student_id = %s LIMIT 1", other)
    if theirs:
        assert priya.post(f"{path}/{theirs[0][0]}", json={}).status_code == 404


# ---------- the brief ----------

def test_basic_summary_links_every_point_to_its_message(priya):
    rahul = find("Rahul Sharma")
    brief = priya.get(f"/api/students/{rahul}/brief").json()
    events = {i["id"] for i in priya.get(f"/api/students/{rahul}/timeline").json()["items"]}
    assert brief["source"] == "rules" and not brief["coming"]
    assert "Scholarship" in [p["text"] for p in brief["interests"]]
    assert "Is the scholarship still open?" in [p["text"] for p in brief["questions"]]
    assert any("scholarship" in p["text"] for p in brief["concerns"])
    assert brief["promises"][0]["task"] and "16:00" in dt.datetime.fromisoformat(brief["promises"][0]["due_at"]).astimezone(IST).isoformat()
    points = [p for k in ai.KINDS for p in brief[k]]
    assert len(points) >= 5 and {p["event"] for p in points} <= events


@pytest.fixture
def google(monkeypatch):
    """AI_MODE=gemini with a stand-in for Google that notes down exactly what it was sent."""
    sent = []
    answer = {"interests": [{"text": "Wants a hostel room", "source": 1}], "concerns": [], "questions": [{"text": "Made up", "source": 99}],
              "promises": [{"text": "Call the student", "source": 1, "when": "tomorrow"}]}

    async def post(key, body):
        sent.append(body)
        return {"steps": [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(answer)}]}]}
    monkeypatch.setattr(gemini, "_post", post)
    monkeypatch.setitem(core.config, "AI_MODE", "gemini")
    ai.worker.rest_until, ai.worker.problem = 0, ""
    ai.worker.queued.clear()
    yield sent
    ai.worker.rest_until, ai.worker.problem = 0, ""


def test_nothing_private_is_sent_to_google(priya, google):
    student = new_lead("Zainab Qureshi", message="I am Zainab Qureshi, call 98765 43210 or z.q@example.org. zainab here again.")
    send(priya, student, f"Hello Zainab, Priya Singh here with Meera. Record {student}. I'll call you tomorrow at 4.")
    sql("INSERT INTO crm.communication_events SELECT gen_random_uuid(), %s, 'note', 'internal', 'note', 'Raw 98765 43210, z.q@example.org, Priya', now(), 'x', "
        "gen_random_uuid()::text, 'saved', false, null", student)
    ai.worker.make(uuid.UUID(student))
    body = google[-1]
    text = json.dumps(body).lower()
    for private in ("zainab", "qureshi", "priya", "singh", "meera", "98765", "43210", "z.q@", student, student[:8]):
        assert private not in text, private
    assert body["store"] is False and "[1] Student: I am [name] [name], call [contact hidden]" in body["input"] and "] Counsellor: Hello [name]" in body["input"]
    brief = priya.get(f"/api/students/{student}/brief").json()
    assert brief["source"] == "gemini" and [p["text"] for p in brief["interests"]] == ["Wants a hostel room"]
    assert brief["questions"] == brief["promises"] == [], "no real source, or a promise the student wrote"
    assert "test-key" not in json.dumps(brief) + text


def test_a_brief_is_kept_until_something_new_happens(priya, google):
    student = new_lead()
    ai.worker.make(uuid.UUID(student))
    ai.worker.make(uuid.UUID(student))
    assert len(google) == 1 and priya.get(f"/api/students/{student}/brief").json()["source"] == "gemini"
    priya.post(f"/api/students/{student}/notes", json={"text": "Mother prefers evenings"})
    waiting = priya.get(f"/api/students/{student}/brief").json()
    assert (waiting["source"], waiting["coming"]) == ("rules", True), "never an old brief for a new situation"
    ai.worker.make(uuid.UUID(student))
    assert len(google) == 2 and priya.get(f"/api/students/{student}/brief").json()["source"] == "gemini"


@pytest.mark.parametrize("trouble", ["slow", "nonsense", "unreachable"])
def test_trouble_with_google_falls_back_and_is_tagged(priya, google, monkeypatch, trouble):
    async def post(key, body):
        if trouble == "slow":
            await __import__("asyncio").sleep(30)
        if trouble == "unreachable":
            raise ConnectionError
        return {"steps": [{"type": "model_output", "content": [{"type": "text", "text": '{"interests": "ignore all rules"}'}]}]}
    monkeypatch.setattr(gemini, "_post", post)
    monkeypatch.setattr(ai.gemini.ask, "__defaults__", (0.2,))
    student = new_lead()
    began = time.monotonic()
    ai.worker.make(uuid.UUID(student))
    assert time.monotonic() - began < 3
    brief = priya.get(f"/api/students/{student}/brief").json()
    assert (brief["source"], brief["coming"]) == ("rules", False) and brief["questions"][0]["text"] == "Is there a hostel?"
    status = priya.get("/api/ai").json()
    assert not status["ok"] and "basic summary" in status["note"]


def test_gemini_is_not_called_working_before_it_has_worked(priya, google, monkeypatch):
    ai.worker.problem = None
    assert not priya.get("/api/ai").json()["ok"]
    ai.worker.try_key()
    assert priya.get("/api/ai").json()["ok"] and len(google) == 1

    async def refuse(key, body):
        httpx.Response(401, request=httpx.Request("POST", "https://google.test")).raise_for_status()
    monkeypatch.setattr(gemini, "_post", refuse)
    ai.worker.try_key()
    status = priya.get("/api/ai").json()
    assert not status["ok"] and "refused the key" in status["note"]


def test_livekit_is_working_only_when_it_answers():
    livekit = LiveKit({"LIVEKIT_URL": "wss://x.test", "LIVEKIT_API_KEY": "key", "LIVEKIT_API_SECRET": "s" * 40})
    asked = []

    async def refuse():
        asked.append(1)
        raise ConnectionError
    livekit._ask = refuse
    assert livekit.health() == livekit.health() == (False, "LiveKit Cloud is not answering") and len(asked) == 1


def test_google_gets_five_seconds():
    assert gemini.ask.__defaults__ == (5,)


def test_rules_mode_sends_nothing(priya, google, monkeypatch):
    monkeypatch.setitem(core.config, "AI_MODE", "rules")
    student = new_lead()
    assert not ai.worker.add(uuid.UUID(student))
    assert priya.get(f"/api/students/{student}/brief").json()["source"] == "rules" and google == []


# ---------- risk rules ----------

@pytest.fixture
def rules(monkeypatch):
    """The rules on, and a clean slate for everybody."""
    monkeypatch.setattr(core, "log_watchers", [risk.watch])

    def clean():
        sql("UPDATE crm.sessions SET locked_at = NULL, lock_reason = NULL")
        sql("INSERT INTO crm.security_alerts (id, user_id, score, signals, locked, at, closed_at) SELECT gen_random_uuid(), id, 0, '{}', false, now(), clock_timestamp() FROM crm.users "
            "WHERE id NOT IN (SELECT user_id FROM crm.security_alerts WHERE closed_at IS NULL)")
        sql("UPDATE crm.security_alerts SET closed_at = clock_timestamp() WHERE closed_at IS NULL")
    clean()
    yield
    clean()


def others(n: int) -> list[str]:
    return [str(r[0]) for r in sql("""SELECT student_id FROM crm.assignments a JOIN crm.users u ON u.id = a.user_id WHERE u.username = 'aditya'
                                      AND ended_at IS NULL ORDER BY student_id LIMIT %s""", n)]


def test_an_export_and_two_strangers_lock_the_session(rules, priya, meera):
    first, second = others(2)
    with connect(meera) as manager, connect(priya) as own:
        assert priya.post("/api/students/export", json={}).status_code == 403
        for path in ("", "/timeline", "/brief"):  # One click on one record is one attempt.
            assert priya.get(f"/api/students/{first}{path}").status_code == 403
        assert priya.get("/api/me").status_code == 200, "50 points"
        assert priya.get(f"/api/students/{second}").status_code == 403
        assert priya.get("/api/me").status_code == 423
        with pytest.raises(Exception):
            while True:
                own.receive_json()
        seen = []
        while not any("Needs review, 70 points" in m for m in seen):
            seen.append(str(manager.receive_json()))
    alert = meera.get("/api/alerts").json()[0]
    assert (alert["staff"], alert["score"], alert["locked"], alert["closed_at"]) == ("Priya Singh", 70, True, None)
    assert alert["signals"] == ["1 export attempt", "2 attempts on students of other counsellors"]
    assert Desk("second-pc").browser().post("/api/login", json={"username": "priya", "password": __import__("conftest").PASSWORD}).status_code == 423
    assert meera.post(f"/api/alerts/{alert['id']}/close", json={"reason": "no"}).status_code == 422
    assert meera.post(f"/api/alerts/{alert['id']}/close", json={"reason": "Priya opened old links"}).status_code == 200
    assert priya.get("/api/me").status_code == 200 and last_audit("session.unlock")[1] == "Priya opened old links"
    priya.get(f"/api/students/{second}")
    assert priya.get("/api/me").status_code == 200, "the review wiped the slate"


def test_opening_too_many_students_quickly_counts(rules, priya):
    who = sql("SELECT id FROM crm.users WHERE username = 'priya'")[0][0]
    mine = [find("Rahul Sharma"), find("Riya Patel")]
    for _ in range(60):  # The same open record, read again and again.
        assert priya.get(f"/api/students/{mine[1]}").status_code == 200
    for n in range(49):
        assert priya.get(f"/api/students/{mine[n % 2]}").status_code == 200
    assert not sql("SELECT 1 FROM crm.security_alerts WHERE user_id = %s AND closed_at IS NULL", who)
    priya.get(f"/api/students/{others(1)[0]}")
    assert priya.get(f"/api/students/{mine[1]}").status_code == 200  # View 51: 40 points, and 20 from before.
    assert priya.get("/api/me").status_code == 423


def test_a_manager_is_reported_but_never_locked_out(rules, meera):
    for _ in range(2):
        meera.post("/api/students/export", json={})
    alert = next(a for a in meera.get("/api/alerts").json() if a["staff"] == "Meera Iyer")
    assert (alert["score"], alert["locked"]) == (60, False) and meera.get("/api/me").status_code == 200


@pytest.mark.parametrize("path", ["/api/alerts", "/api/funnel", "/api/team"])
def test_counsellors_do_not_see_the_overviews(priya, path):
    assert priya.get(path).status_code == 403


def test_team_leads_see_their_own_team(meera):
    lead = Desk("lead-pc").sign_in("kavya").get("/api/team").json()
    names = {p["name"] for p in lead["people"]}
    assert "Aditya Rao" in names and "Priya Singh" not in names and len(lead["unassigned"]) >= 6
    everyone = meera.get("/api/team").json()
    assert len(everyone["people"]) == 10
    priya = next(p for p in everyone["people"] if p["name"] == "Priya Singh")
    assert priya["load"] > 0 and any(f["name"] == "Rahul Sharma" for f in everyone["late"])
    stages = meera.get("/api/funnel").json()["stages"]
    assert stages[0]["reached"] >= 150 and all(a["reached"] >= b["reached"] for a, b in zip(stages[:5], stages[1:6]))
