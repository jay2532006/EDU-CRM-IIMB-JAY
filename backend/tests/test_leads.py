"""Enquiries, duplicates, shared contacts, allocation, the pipeline and the timeline."""

import re
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import Desk, connect, last_audit, sql, student_of
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from educrm import api, broker, core, intake
from educrm.intake import Arrival, Counsellor, choose

public = TestClient(api.app, base_url="https://public")
numbers = iter(range(50000, 99999))


def new_number() -> str:
    return f"+91 00000 {next(numbers)}"


def enquire(name: str, phone: str = "", **changes) -> uuid.UUID:
    """Sends the public form and returns the student it made."""
    body = {"key": str(uuid.uuid4()), "name": name, "course": "B.Tech CSE", "language": "Hindi", "phone": phone, "message": "What are the fees?",
            "consent": ["whatsapp", "email"], "is_minor": False} | changes
    reply = public.post("/api/public/enquiry", json=body)
    assert reply.status_code == 200 and set(reply.json()) == {"ok", "chat"}, reply.text
    return sql("SELECT student_id FROM crm.communication_events WHERE provider = 'web-form' AND provider_event_id = %s", body["key"])[0][0]


def email_from(address: str, name: str = "Sender", event: str = "") -> uuid.UUID | None:
    """An arrival whose sender the channel itself proves. Phase 3 connects the real mailbox to this."""
    return intake.receive(Arrival(channel="email", type="message", provider="test-mail", provider_event_id=event or str(uuid.uuid4()), text="Hello",
                                  name=name, course="BBA", source="email", contacts=[{"kind": "email", "value": address, "proven": True}]))


def review_for(browser, student) -> dict | None:
    return next((r for r in browser.get("/api/reviews").json() if r["student"]["id"] == str(student)), None)


def owner(student) -> str | None:
    rows = sql("SELECT u.username FROM crm.assignments a JOIN crm.users u ON u.id = a.user_id WHERE student_id = %s AND ended_at IS NULL", student)
    return rows[0][0] if rows else None


def contact_links(student) -> int:
    return sql("SELECT count(*) FROM vault.student_contacts WHERE student_id = %s", student)[0][0]


# ---------- seed ----------

def test_seed_has_exactly_three_leads_about_to_be_lost():
    unanswered = {r[0] for r in sql("""SELECT s.name FROM crm.students s JOIN LATERAL (SELECT direction FROM crm.communication_events
        WHERE student_id = s.id AND channel <> 'note' ORDER BY at DESC LIMIT 1) last ON true WHERE is_synthetic AND direction = 'inbound'""")}
    overdue = {r[0] for r in sql("SELECT s.name FROM crm.followups f JOIN crm.students s ON s.id = f.student_id WHERE done_at IS NULL AND due_at < now()")}
    closing = {r[0] for r in sql("SELECT s.name FROM crm.leads l JOIN crm.students s ON s.id = l.student_id WHERE deadline <= current_date + 7")}
    assert (unanswered, overdue, closing) == ({"Rahul Sharma", "Riya Patel"}, {"Rahul Sharma"}, {"Ananya Verma"})
    assert sql("SELECT count(*) FROM crm.communication_events WHERE provider = 'seed'")[0][0] == 500
    assert sql("SELECT count(*) FROM crm.communication_events WHERE at > now()")[0][0] == 0
    assert not sql("SELECT 1 FROM crm.communication_events WHERE provider = 'seed' AND channel IN ('whatsapp', 'sms', 'call') AND NOT is_simulated")


# ---------- the public form ----------

def test_enquiry_becomes_an_assigned_lead_and_appears_live(desk):
    priya = desk.sign_in("priya")
    with connect(priya) as socket:  # Signed in now, main course CSE, speaks Hindi.
        student = enquire("Asha Kumar", "+91 00000 41234", message="Fees? Call 00000 41234 or asha.k@example.com")
        assert socket.receive_json() == {"type": "leads", "student": str(student), "new": True}
    record = priya.get(f"/api/students/{student}").json()
    assert (record["stage"], record["counsellor"], record["phone"], record["email"]) == ("New", "Priya Singh", "•••••• 1234", "a•••@e•••.com")
    assert re.fullmatch(r"Priya: .*\(\d+ of 25\), mainly handles B.Tech CSE, speaks Hindi, signed in now", record["assigned_why"])
    assert record["is_provisional"] and record["consent"]["whatsapp"] is True and record["consent"]["sms"] is False
    items = priya.get(f"/api/students/{student}/timeline").json()["items"]
    assert {i["kind"] for i in items} == {"message", "stage", "assigned"}
    assert next(i["text"] for i in items if i["kind"] == "message") == "Fees? Call [contact hidden] or [contact hidden]"


def test_live_news_goes_only_to_people_who_may_see_the_student(desk):
    with connect(desk.sign_in("priya")) as priya, connect(Desk("other").sign_in("vikram")) as vikram, connect(Desk("lead").sign_in("kavya")) as kavya:
        theirs = enquire("Live One", new_number())
        assert owner(theirs) == "priya" and priya.receive_json()["student"] == str(theirs)
        mine = enquire("Live Two", new_number(), course="B.Com", language="English")  # Vikram's main course.
        assert owner(mine) == "vikram"
        assert vikram.receive_json()["student"] == str(mine), "the first thing Vikram hears is about Vikram's own lead"
        sql("UPDATE crm.assignments SET ended_at = now() WHERE student_id = %s", mine)
        with Session(core.engine) as db:
            core.lead_changed(db, mine)
        assert kavya.receive_json()["student"] == str(mine), "the other team's lead hears only once nobody has the student"


def test_same_submission_five_times_is_stored_once():
    key, phone = str(uuid.uuid4()), new_number()
    with ThreadPoolExecutor(5) as pool:
        students = set(pool.map(lambda _: enquire("Double Tap", phone, key=key), range(5)))
    assert len(students) == 1 and sql("SELECT count(*) FROM crm.students WHERE name = 'Double Tap'")[0][0] == 1


@pytest.mark.parametrize("changes, says", [
    ({"phone": ""}, "Give a phone number or an email"), ({"phone": "12345"}, "not a valid phone number"),
    ({"email": "nobody"}, "not a valid email"), ({"is_minor": True}, "parent or guardian"), ({"course": "Astrology"}, "course"),
    ({"name": " "}, "name"), ({"message": ""}, "message"), ({"consent": ["fax"]}, "Check these fields")])
def test_bad_enquiries_are_refused_and_store_nothing(changes, says):
    count = "SELECT (SELECT count(*) FROM crm.students), (SELECT count(*) FROM vault.contacts)"
    before = sql(count)
    body = {"key": str(uuid.uuid4()), "name": "Bad Form", "course": "BBA", "language": "Hindi", "phone": new_number(), "message": "Hi", "consent": ["sms"],
            "is_minor": False} | changes
    reply = public.post("/api/public/enquiry", json=body)
    assert reply.status_code == 422 and says in reply.text and sql(count) == before


def test_under_18_with_a_guardian_is_accepted():
    student = enquire("Young One", new_number(), is_minor=True, guardian_consent=True)
    assert sql("SELECT is_minor, guardian_consent FROM crm.students WHERE id = %s", student) == [(True, True)]


# ---------- shared contacts and duplicates ----------

def test_siblings_on_one_parents_number_stay_separate(desk):
    phone, manager = new_number(), desk.sign_in("meera")
    brother, sister = enquire("Rohit Nanda", phone), enquire("Simran Nanda", phone)
    assert brother != sister and contact_links(brother) == contact_links(sister) == 1
    review = review_for(manager, sister)
    assert [m["name"] for m in review["matches"]] == ["Rohit Nanda"] and review["suggested"] is None
    assert not review_for(manager, brother)
    assert manager.post(f"/api/reviews/{review['id']}/different", json={}).status_code == 200
    assert manager.post(f"/api/reviews/{review['id']}/same", json={"student_id": str(brother)}).status_code == 409, "already decided"
    assert not review_for(manager, sister)
    assert all(manager.get(f"/api/students/{s}").status_code == 200 for s in (brother, sister))


def test_a_typed_number_never_joins_a_record_by_itself_and_a_person_can_join_it(desk):
    phone, manager = new_number(), desk.sign_in("meera")
    first = enquire("Meher Gill", phone)
    second = enquire("meher gill", phone[4:].replace(" ", "-"), email="meher@example.com", message="Me again")
    assert first != second
    review = review_for(manager, second)
    assert review["suggested"] == str(first)
    assert manager.post(f"/api/reviews/{review['id']}/same", json={"student_id": student_of("priya")}).status_code == 422, "not one of the matches"
    assert manager.post(f"/api/reviews/{review['id']}/same", json={}).status_code == 422
    kept = manager.post(f"/api/reviews/{review['id']}/same", json={"student_id": str(first)}).json()
    assert (kept["id"], kept["email"]) == (str(first), "m•••@e•••.com")
    texts = [i["text"] for i in manager.get(f"/api/students/{first}/timeline").json()["items"] if i["kind"] == "message"]
    assert sorted(texts) == ["Me again", "What are the fees?"]
    assert manager.get(f"/api/students/{second}").status_code == 403 and owner(second) is None
    assert manager.post("/api/students/search", json={"name": "meher gill"}).json()["total"] == 1
    assert (contact_links(first), contact_links(second)) == (2, 0)
    third = enquire("Meher Gill", phone)
    assert [m["id"] for m in review_for(manager, third)["matches"]] == [str(first)], "a joined record is not offered again"


def test_a_proven_contact_joins_its_one_student():
    student = enquire("Proven Person", "", email="proven@example.com")
    assert email_from("Proven@Example.com") == student
    assert sql("SELECT is_provisional FROM crm.students WHERE id = %s", student) == [(False,)]
    assert email_from("proven@example.com", event="same-id") == student and email_from("proven@example.com", event="same-id") is None
    assert sql("SELECT count(*) FROM crm.communication_events WHERE student_id = %s", student)[0][0] == 3
    assert contact_links(student) == 1


def test_a_proven_contact_shared_by_two_students_joins_neither(desk):
    children = {enquire("Child One", "", email="parent@example.com"), enquire("Child Two", "", email="parent@example.com")}
    sender = email_from("parent@example.com", "Parent")
    assert sender not in children
    assert {m["id"] for m in review_for(desk.sign_in("meera"), sender)["matches"]} == {str(c) for c in children}


def test_two_people_enquiring_at_once_with_one_number_are_still_noticed():
    phone = new_number()
    with ThreadPoolExecutor(4) as pool:
        students = list(pool.map(lambda n: enquire(f"Rush {n}", phone), range(4)))
    reviews = sql("SELECT cardinality(candidate_ids) FROM crm.match_reviews WHERE student_id = ANY(%s) ORDER BY 1", students)
    assert reviews == [(1,), (2,), (3,)]


def test_reviews_follow_the_role_table(desk):
    phone, lead, other_lead = new_number(), desk.sign_in("arjun"), Desk("south").sign_in("kavya")
    one, two = enquire("Team One", phone), enquire("Team Two", phone)
    north = sql("SELECT id FROM crm.users WHERE username = 'priya'")[0][0]
    south = sql("SELECT id FROM crm.users WHERE username = 'aditya'")[0][0]
    sql("UPDATE crm.assignments SET user_id = %s WHERE student_id = %s AND ended_at IS NULL", south, one)
    sql("UPDATE crm.assignments SET user_id = %s WHERE student_id = %s AND ended_at IS NULL", north, two)
    review = review_for(lead, two)
    assert (review["matches"], review["hidden"]) == ([], 1) and "Team One" not in lead.get("/api/reviews").text
    assert lead.post(f"/api/reviews/{review['id']}/same", json={"student_id": str(one)}).status_code == 403
    assert not review_for(other_lead, two)
    assert other_lead.post(f"/api/reviews/{review['id']}/different", json={}).status_code == 403
    assert last_audit("student.review")[0] == "refused"
    assert Desk("c").sign_in("priya").get("/api/reviews").status_code == 403


# ---------- allocation ----------

def person(name, courses=("CSE",), languages=("English",), load=5, capacity=10, online=False):
    return Counsellor(uuid.uuid4(), name, list(courses), list(languages), capacity, load, online)


@pytest.mark.parametrize("people, winner, why", [
    ([person("Asha A", load=5), person("Bina B", load=2)], "Bina B", "Bina: lightest load (2 of 10), mainly handles CSE"),
    ([person("Asha A", ("ECE", "CSE")), person("Bina B")], "Bina B", "Bina: lightest load (5 of 10), mainly handles CSE"),
    ([person("Asha A"), person("Bina B", languages=("Hindi",))], "Bina B", "Bina: lightest load (5 of 10), mainly handles CSE, speaks Hindi"),
    ([person("Asha A", load=4), person("Bina B", online=True)], "Bina B", "Bina: has room (5 of 10), mainly handles CSE, signed in now"),
    ([person("Asha A", load=10), person("Bina B", load=9)], "Bina B", "Bina: lightest load (9 of 10), mainly handles CSE"),
    ([person("Asha A", ("ECE",), load=0), person("Bina B", ("ECE", "CSE"), load=9)], "Bina B", "Bina: lightest load (9 of 10), handles CSE"),
])
def test_allocation_rules(people, winner, why):
    best, reason = choose(people, "CSE", "Hindi")
    assert (best.name, reason) == (winner, why)


def test_nobody_suitable_leaves_the_lead_waiting():
    assert choose([person("Asha A", ("ECE",)), person("Bina B", load=10)], "CSE", "Hindi") is None


def test_a_waiting_lead_can_be_allocated_by_a_team_lead_inside_the_team(desk):
    sql("UPDATE crm.users SET on_shift = false")
    try:
        student = enquire("Nobody Home", new_number())
        assert owner(student) is None
        lead = desk.sign_in("kavya")
        assert lead.post(f"/api/students/{student}/allocate").status_code == 409
    finally:
        sql("UPDATE crm.users SET on_shift = true")
    assert Desk("c").sign_in("priya").get(f"/api/students/{student}").status_code == 403
    assert lead.post(f"/api/students/{student}/allocate").json()["counsellor"] in ("Aditya Rao", "Divya Menon")
    assert lead.post(f"/api/students/{student}/allocate").status_code == 409
    assert desk.sign_in("arjun").get(f"/api/students/{student}").status_code == 403, "now it belongs to the other team"


# ---------- pipeline and timeline ----------

def test_moves_are_recorded_and_cannot_overwrite_each_other(desk):
    priya, student = desk.sign_in("priya"), enquire("Mover One", new_number())
    sql("UPDATE crm.assignments SET user_id = (SELECT id FROM crm.users WHERE username = 'priya') WHERE student_id = %s", student)

    def move(**body):
        return priya.post(f"/api/students/{student}/stage", json=body)
    assert move(expected="New", to="Contacted").json()["stage"] == "Contacted"
    stale = move(expected="New", to="Lost", reason="Went elsewhere")
    assert stale.status_code == 409 and "already moved this lead to Contacted" in stale.text
    assert move(expected="Contacted", to="Lost").status_code == 422
    assert move(expected="Contacted", to="Nowhere").status_code == 422
    assert move(expected="Contacted", to="Lost", reason="Joined another college, ring 98765 43210").status_code == 200
    items = [i for i in priya.get(f"/api/students/{student}/timeline").json()["items"] if i["kind"] == "stage"]
    assert [(i["from"], i["to"], i["staff"]) for i in items] == [("Contacted", "Lost", "Priya Singh"), ("New", "Contacted", "Priya Singh"), (None, "New", None)]
    assert items[0]["text"] == "Joined another college, ring [contact hidden]"


@pytest.mark.parametrize("username", ["priya", "arjun", "meera"])
def test_pipeline_shows_only_permitted_students(desk, username):
    browser = desk.sign_in(username)
    board = browser.get("/api/pipeline").json()
    assert [c["stage"] for c in board] == ["New", "Contacted", "Qualified", "Counselling", "Applied", "Confirmed", "Lost"]
    assert sum(c["total"] for c in board) == browser.post("/api/students/search", json={}).json()["total"]
    for column in board:
        ids, page = [], 1
        while len(ids) < column["total"]:
            (part,) = browser.get(f"/api/pipeline?stage={column['stage']}&page={page}").json()
            assert 0 < len(part["students"]) <= 25
            ids, page = ids + [s["id"] for s in part["students"]], page + 1
        assert len(set(ids)) == column["total"]


def test_student_pages_refuse_strangers_and_are_audited(desk):
    browser, hidden = desk.sign_in("priya"), student_of("karan")
    for action, reply in {
        "student.timeline": lambda: browser.get(f"/api/students/{hidden}/timeline"),
        "student.note": lambda: browser.post(f"/api/students/{hidden}/notes", json={"text": "Hi"}),
        "student.stage": lambda: browser.post(f"/api/students/{hidden}/stage", json={"expected": "New", "to": "Applied"}),
    }.items():
        assert (reply().status_code, last_audit(action)[0::2]) == (403, ("refused", hidden)), action
    assert browser.post(f"/api/students/{hidden}/allocate").status_code == 403


def test_notes_hide_contacts_and_long_timelines_page_without_gaps(desk):
    browser, student = desk.sign_in("priya"), student_of("priya")
    links = contact_links(student)
    said = browser.post(f"/api/students/{student}/notes", json={"text": f"Father is on {new_number()}, rank 12345"})
    assert said.json() == {"contacts_hidden": 1} and contact_links(student) == links + 1
    sql("""INSERT INTO crm.communication_events SELECT gen_random_uuid(), %s, 'note', 'internal', 'note', 'Note ' || n, now() - n * interval '1 second', 'staff',
           gen_random_uuid()::text, 'saved', false FROM generate_series(1, 60) n""", student)
    pages, page = [], 1
    while True:
        reply = browser.get(f"/api/students/{student}/timeline?page={page}").json()
        pages.append(reply["items"])
        if not reply["more"]:
            break
        page += 1
    items = [i for p in pages for i in p]
    everything = sql("""SELECT (SELECT count(*) FROM crm.communication_events WHERE student_id = %s) + (SELECT count(*) FROM crm.assignments WHERE student_id = %s)
                        + (SELECT count(*) FROM crm.pipeline_events p JOIN crm.leads l ON l.id = p.lead_id WHERE l.student_id = %s)""", student, student, student)[0][0]
    assert len(items) == len({i["id"] for i in items}) == everything and all(len(p) <= 25 for p in pages)
    assert [i["at"] for i in items] == sorted((i["at"] for i in items), reverse=True)
    assert "Father is on [contact hidden], rank 12345" in [i["text"] for i in items]
