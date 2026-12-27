"""Made-up staff and students. The same every time."""

import datetime as dt
import random
import uuid

from argon2 import PasswordHasher
from sqlalchemy import Connection, insert, select

from .models import (CLOSED, COURSES, STAGES, Assignment, Communication, Consent, Device, FollowUp, Lead, MatchReview, PipelineEvent, Student, Team,
                     User, now)
from .vault import Vault

TEAMS = ("North", "South")
CSE, ECE, BBA, BCOM, MBA, DATA = COURSES
STAFF = [  # username, name, role, team, courses with the main one first, languages
    ("meera", "Meera Iyer", "manager", None, [], ["English", "Hindi", "Tamil"]),
    ("arjun", "Arjun Mehta", "team_lead", 0, [], ["English", "Hindi"]),
    ("kavya", "Kavya Nair", "team_lead", 1, [], ["English", "Malayalam"]),
    ("priya", "Priya Singh", "counsellor", 0, [CSE, ECE, DATA], ["English", "Hindi"]),
    ("rohan", "Rohan Das", "counsellor", 0, [ECE, CSE], ["English", "Bengali", "Hindi"]),
    ("sana", "Sana Khan", "counsellor", 0, [BBA, MBA, BCOM], ["English", "Hindi"]),
    ("vikram", "Vikram Joshi", "counsellor", 0, [BCOM, BBA], ["English", "Hindi"]),
    ("neha", "Neha Gupta", "counsellor", 0, [MBA, BBA], ["English", "Hindi"]),
    ("aditya", "Aditya Rao", "counsellor", 1, [CSE, DATA], ["English", "Kannada"]),
    ("divya", "Divya Menon", "counsellor", 1, [DATA, ECE, CSE], ["English", "Malayalam"]),
    ("imran", "Imran Ali", "counsellor", 1, [BBA, BCOM], ["English", "Hindi"]),
    ("lakshmi", "Lakshmi Pillai", "counsellor", 1, [MBA, BCOM], ["English", "Tamil", "Malayalam"]),
    ("karan", "Karan Bose", "counsellor", 1, [ECE, DATA], ["English", "Bengali"]),
]
FIRST = ("Aarav", "Aisha", "Ishaan", "Diya", "Kabir", "Anika", "Vihaan", "Sara", "Reyansh", "Myra", "Arnav", "Kiara", "Dev",
         "Tara", "Yash", "Pooja", "Nikhil", "Sneha", "Farhan", "Zoya", "Harsh", "Isha", "Manav", "Ritika", "Samir")
LAST = ("Agarwal", "Banerjee", "Chopra", "Desai", "Fernandes", "Ghosh", "Hussain", "Jain", "Kulkarni", "Mishra", "Naidu", "Reddy", "Shah", "Thomas", "Yadav")
STUDENTS, EVENTS, FOLLOWUPS, WAITING = 150, 500, 50, 6
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SIMULATED = ("whatsapp", "sms", "call")  # Channels with no real provider behind them in this demo.

# What the student asked and how the office answered: channel, text, channel, text.
EXCHANGES = (
    ("webchat", "What are the total fees for four years, and can I pay in instalments?", "webchat", "Yes, fees can be paid by semester. I have shared the fee page."),
    ("whatsapp", "Is there a separate hostel for first-year students?", "whatsapp", "Yes, first-year students have their own block, two to a room."),
    ("email", "Which documents do I need for the application?", "email", "Your mark sheets, a photo and an identity proof. The full list is attached to the form."),
    ("sms", "When does the application close?", "sms", "The closing date is on your application page. I will remind you a week before."),
    ("call", "Call from the student: asked how placements work for this course.", "email", "Here is last year's placement summary, as discussed on the call."),
    ("video", "Video call with the student: a walk through the labs and the library.", "webchat", "Thanks for joining. The campus map we looked at is on the course page."),
    ("walkin", "Visited the campus desk with a parent and took a prospectus.", "sms", "Thank you for visiting. Write here if any question comes up."),
    ("webchat", "Do you accept my state board marks?", "webchat", "Yes, state board marks are accepted. There is no conversion."),
    ("whatsapp", "Can I change my branch after the first year?", "call", "Call to the student: explained how a branch change works after first year."),
    ("email", "Is an entrance score compulsory?", "email", "An entrance score helps, but you can also apply with your Class 12 marks."),
    ("sms", "Is there a bus from the railway station?", "sms", "Yes, the college bus runs every morning and evening on working days."),
    ("call", "Call from a parent: asked about safety and hostel timings.", "whatsapp", "The hostel rules we talked about are on the hostel page."),
)


def working_hours(at: dt.datetime) -> dt.datetime:
    """Squeezes any time into 9:30 to 18:30 of the same day, keeping the order. Give it yesterday or earlier."""
    at = at.astimezone(IST)
    midnight = at.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + dt.timedelta(hours=9, minutes=30) + (at - midnight) * 9 / 24


def is_empty(db: Connection) -> bool:
    return db.execute(select(User.id).limit(1)).first() is None


def fill(db: Connection, vault_config: dict[str, str], password: str, devices: dict[str, str]) -> None:
    rng = random.Random(2026)

    def new_id() -> uuid.UUID:
        return uuid.UUID(int=rng.getrandbits(128), version=4)

    teams = [{"id": new_id(), "name": n} for n in TEAMS]
    db.execute(insert(Team), teams)
    hashed = PasswordHasher().hash(password)  # Shared on purpose: one demo password.
    staff = [{"id": new_id(), "username": u, "name": n, "role": r, "team_id": None if t is None else teams[t]["id"],
              "password_hash": hashed, "active": True, "courses": c, "languages": s} for u, n, r, t, c, s in STAFF]
    db.execute(insert(User), staff)
    if devices:
        db.execute(insert(Device), [{"id": new_id(), "name": n, "fingerprint": f, "status": "approved"} for n, f in devices.items()])

    counsellors = [s for s in staff if s["role"] == "counsellor"]
    vault = Vault(vault_config)
    names = [n[0] for n in NAMED]
    everyone = [f"{f} {l}" for f in FIRST for l in LAST]
    names += rng.sample(everyone, STUDENTS - len(names))
    present = now()
    load = {c["id"]: 0 for c in counsellors}
    students, leads, assignments, moves, events, followups, consents, reviews = ([] for _ in range(8))

    def say(student: dict, at: dt.datetime, channel: str, direction: str, text: str, by: uuid.UUID | None = None, type: str = "message") -> uuid.UUID:
        events.append({"id": new_id(), "student_id": student["id"], "channel": channel, "direction": direction, "content": text, "at": at,
                       "type": "session" if channel in ("call", "video") else type, "provider": "seed", "provider_event_id": str(len(events)),
                       "status": "completed" if channel in ("call", "video", "walkin") else "received" if direction == "inbound" else "delivered",
                       "is_simulated": channel in SIMULATED, "user_id": by})
        return events[-1]["id"]

    others = STUDENTS - len(NAMED) - WAITING
    left = EVENTS - NAMED_EVENTS - WAITING
    pairs = [left // 2 // others + (i < left // 2 % others) for i in range(others)]  # Every question here is answered.
    rng.shuffle(pairs)
    for i, name in enumerate(names):
        waiting = i >= STUDENTS - WAITING
        sibling = i == STUDENTS - 1  # Shares a parent's number with an earlier student, so it waits for a person to decide.
        if sibling:
            elder = next(s for s in students[len(NAMED):] if any(a["student_id"] == s["id"] and a["user_id"] == counsellors[1]["id"] for a in assignments))
            name = f"{rng.choice([f for f in FIRST if f not in elder['name']])} {elder['name'].split()[1]}"
        number = names.index(elder["name"]) if sibling else i
        phone = "+91 00000 14821" if i == 0 else f"+91 00000 {20000 + number * 37:05d}"  # An impossible range.
        email = f"{name.lower().replace(' ', '.')}{i}@example.com"
        minor = i >= len(NAMED) and rng.random() < 0.15
        course = NAMED[i][1] if i < len(NAMED) else rng.choice(COURSES)
        student = {"id": new_id(), "name": name, "course": course, "language": rng.choice(("English", "Hindi", "Hindi", "Kannada", "Tamil")),
                   "is_minor": minor, "guardian_consent": minor, "is_synthetic": True, "is_provisional": waiting}
        for kind, value in (("phone", phone), ("email", email)):
            student[f"{kind}_masked"] = vault.store(db, student["id"], kind, value, False)
        students.append(student)

        started = working_hours(present - dt.timedelta(days=rng.randint(12, 60), minutes=rng.randint(0, 600)))
        owner = None
        if i < len(NAMED):
            owner = counsellors[0]["id"]
            stage, application, days = NAMED[i][2:]
            started = tell_named_story(i, student, owner, present, say, followups, new_id)
        elif waiting:
            stage, application, days = "New", "not_started", rng.randint(20, 60)
            started = working_hours(present - dt.timedelta(hours=rng.randint(26, 60)))
            say(student, started, "note", "internal", "Added from the education fair sign-up list.", type="note")
        else:
            stage = rng.choices(STAGES, (0, 26, 21, 19, 14, 10, 10))[0]
            application = "complete" if stage in ("Applied", "Confirmed") else rng.choice(("not_started", "not_started", "incomplete"))
            days = rng.randint(20, 60)
            owner = min((c for c in counsellors if course in c["courses"]), key=lambda c: load[c["id"]])["id"]
            step = (present - dt.timedelta(hours=26) - started) / (2 * pairs[i - len(NAMED)] + 1)
            for n, (asked_on, question, answered_on, answer) in enumerate(rng.sample(EXCHANGES, pairs[i - len(NAMED)])):
                say(student, working_hours(started + step * 2 * n), asked_on, "inbound", question, type="message" if n else "enquiry")
                say(student, working_hours(started + step * (2 * n + 1)), answered_on, "outbound", answer, owner)
        student["created_at"] = started
        source = "the education fair" if waiting else "the enquiry page"
        leads.append({"id": new_id(), "student_id": student["id"], "stage": stage, "source": source, "application": application,
                      "deadline": (present + dt.timedelta(days=days)).astimezone(IST).date(), "created_at": started})
        path = [s for s in STAGES[:STAGES.index(stage) + 1] if s not in CLOSED or s == stage]
        if stage == "Lost":
            path = ["New", "Contacted", "Lost"]
        gap = (present - dt.timedelta(hours=26) - started) / (len(path) + 1)
        for n, to in enumerate(path):
            moves.append({"id": new_id(), "lead_id": leads[-1]["id"], "from_stage": path[n - 1] if n else None, "to_stage": to, "at": working_hours(started + gap * n) if n else started,
                          "user_id": owner if n else None, "reason": "Chose another college." if to == "Lost" else None})
        if owner:
            load[owner] += stage not in CLOSED
            lead_of_team = next(s for s in staff if s["role"] == "team_lead" and s["team_id"] == next(c for c in counsellors if c["id"] == owner)["team_id"])
            assignments.append({"id": new_id(), "student_id": student["id"], "user_id": owner, "assigned_by": lead_of_team["id"],
                                "reason": f"Handles {course}", "created_at": started + dt.timedelta(minutes=10)})
        for channel in ("call", "whatsapp", "sms", "email", "webchat", "video"):
            consents.append({"id": new_id(), "student_id": student["id"], "channel": channel, "source": source, "at": started,
                             "granted": i < len(NAMED) or rng.random() < 0.85})
        if sibling:
            reviews.append({"id": new_id(), "student_id": student["id"], "candidate_ids": [elder["id"]], "created_at": started})

    # Only Rahul's callback is overdue. The rest are done, or far enough ahead to stay that way through the demo.
    owners = {a["student_id"]: a["user_id"] for a in assignments}
    for n, student in enumerate(rng.sample(students[len(NAMED):-WAITING], FOLLOWUPS - len(followups))):
        done = n < 30
        due = present + (dt.timedelta(days=-rng.randint(1, 9)) if done else dt.timedelta(days=rng.randint(3, 10)))
        due = due.astimezone(IST).replace(hour=rng.randint(10, 17), minute=rng.choice((0, 30)), second=0, microsecond=0)
        followups.append({"id": new_id(), "student_id": student["id"], "user_id": owners[student["id"]], "due_at": due, "promised": False, "source_event_id": None,
                          "what": rng.choice(("Check that the application form is finished", "Ask how the campus visit went", "Share the hostel form", "Call about course choice")),
                          "done_at": due if done else None, "created_at": due - dt.timedelta(days=2)})
    for table, rows in ((Student, students), (Lead, leads), (Assignment, assignments), (PipelineEvent, moves), (Communication, events),
                        (FollowUp, followups), (Consent, consents), (MatchReview, reviews)):
        db.execute(insert(table), rows)


# Name, course, stage, application, days until the admission deadline.
NAMED = (("Rahul Sharma", CSE, "Counselling", "not_started", 30), ("Ananya Verma", ECE, "Counselling", "incomplete", 4),
         ("Riya Patel", DATA, "Contacted", "not_started", 30))
NAMED_EVENTS = 14


def tell_named_story(i: int, student: dict, priya: uuid.UUID, present: dt.datetime, say, followups: list, new_id) -> dt.datetime:
    """The three leads about to be lost. Returns when the story starts."""
    def ago(**time) -> dt.datetime:
        return working_hours(present - dt.timedelta(**time))

    if i == 0:
        # The last 4 PM that is at least an hour past, so the promise is always broken and the dates never look stale.
        due = (present - dt.timedelta(hours=1)).astimezone(IST)
        due = (due - dt.timedelta(days=due.hour < 16)).replace(hour=16, minute=0, second=0, microsecond=0)
        start = due - dt.timedelta(days=5, hours=3)
        say(student, start, "webchat", "inbound", "I want to join B.Tech CSE. What are the total fees, and is there an instalment plan?", type="enquiry")
        say(student, start + dt.timedelta(hours=2), "webchat", "outbound", "Yes, fees can be paid by semester. I have shared the fee page.", priya)
        say(student, due - dt.timedelta(days=3), "whatsapp", "inbound", "Is the hostel separate for first-year students?")
        say(student, due - dt.timedelta(days=2), "video", "outbound", "Video call with the student and a parent, 14 minutes. Main worry: the scholarship result.", priya)
        promise = say(student, due - dt.timedelta(hours=22, minutes=40), "whatsapp", "outbound", "I'll call you tomorrow at 4 PM about the scholarship.", priya)
        say(student, due + dt.timedelta(minutes=45), "webchat", "inbound", "I waited for the call at 4. Is the scholarship still open? Another college wants my answer this week.")
        followups.append({"id": new_id(), "student_id": student["id"], "user_id": priya, "what": "Call about the scholarship", "due_at": due, "promised": True,
                          "source_event_id": promise, "done_at": None, "created_at": due - dt.timedelta(hours=22, minutes=35)})
    elif i == 1:
        start = ago(days=9)
        say(student, start, "email", "inbound", "Which documents do I need to apply for B.Tech ECE?", type="enquiry")
        say(student, ago(days=8), "email", "outbound", "Your mark sheets, a photo and an identity proof. You can upload them one by one.", priya)
        say(student, ago(days=3), "call", "outbound", "Call to the student: two documents are still missing. The student is waiting for the school to issue them.", priya)
        say(student, ago(days=2), "email", "outbound", "Still missing: the Class 12 mark sheet and the transfer certificate. The form closes this week.", priya)
    else:
        start = ago(days=4)
        say(student, start, "webchat", "inbound", "Does the Data Science course teach Python from the beginning?", type="enquiry")
        say(student, ago(days=3, hours=20), "webchat", "outbound", "Yes, it starts from zero. No coding is needed before you join.", priya)
        say(student, ago(days=2), "video", "outbound", "Video call with the student: showed the first-year timetable and the computer lab.", priya)
        say(student, ago(hours=26), "whatsapp", "inbound", "My parents want to visit on Saturday. Can someone show us the hostel?")
    return start
