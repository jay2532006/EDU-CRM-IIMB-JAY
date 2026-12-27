"""Turns "tomorrow at 4" into a real time in India, and finds promises in what the office wrote. No AI decides a date."""

import datetime as dt
import re

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))  # India has no daylight saving time.
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
PARTS = {"morning": 10, "afternoon": 15, "evening": 18, "tonight": 19, "night": 19}
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}

MONTH = rf"(?:{'|'.join(MONTHS)})[a-z]*"
MERIDIEM = r"\s*(?P<m{0}>[ap])\.?m\b\.?"
CLOCK = re.compile(
    rf"\b(?:(?:at|by|around|before|after)\s+)?(?P<h1>\d{{1,2}})(?:[:.](?P<n1>\d{{2}}))?{MERIDIEM.format(1)}"
    rf"|\b(?:at|by|around|before|after)\s+(?P<h2>\d{{1,2}})(?:[:.](?P<n2>\d{{2}}))?\b(?!\s*(?:st|nd|rd|th|days?|weeks?|hours?|minutes?|%|,?\d|{MONTH}))"
    rf"|\b(?:(?:at|by|before)\s+)?(?P<noon>noon)\b", re.I)
SOON = re.compile(r"\bin\s+(?P<n>\d{1,2}|an?|one|two|three|four|five)\s+(?P<unit>minute|min|hour|day|week)s?\b", re.I)
DAY = re.compile(
    rf"\b(?P<after>day after tomorrow)|\b(?P<tomorrow>tomorrow|tmrw)\b|\b(?P<today>today|tonight|this (?:morning|afternoon|evening))\b"
    rf"|\b(?P<week>next week)\b|\b(?:on |by |this |next )?(?P<weekday>{'|'.join(DAYS)})\b"
    rf"|\b(?:on |by )?(?:the )?(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of )?(?P<mo1>{MONTH})\b|\b(?:on |by )?(?P<mo2>{MONTH})\s+(?P<d2>\d{{1,2}})\b", re.I)
PART = re.compile(r"\b(?:in the )?(morning|afternoon|evening|tonight|night)\b", re.I)


def resolve(text: str, said_at: dt.datetime) -> dt.datetime | None:
    """The time a text names, seen from the moment it was said in India. None if it names no time or an impossible one."""
    said = said_at.astimezone(IST)
    if soon := SOON.search(text):
        n = int(soon["n"]) if soon["n"].isdigit() else WORDS[soon["n"].lower()]
        unit = {"min": "minutes"}.get(soon["unit"].lower(), soon["unit"].lower() + "s")
        later = said + dt.timedelta(**{unit: n})
        if unit in ("minutes", "hours"):
            return later.replace(second=0, microsecond=0)
        day = later.date()
    else:
        day = find_day(text, said.date())
    clock, part = CLOCK.search(text), PART.search(text)
    if day is None and clock is None and not part:
        return None
    try:
        hour, minute = read_clock(clock, part) if clock else (PARTS[part[1].lower()] if part else 10, 0)
        due = dt.datetime.combine(day or said.date(), dt.time(hour, minute), IST)
    except (ValueError, OverflowError):  # "at 45"
        return None
    if day is None and due <= said:  # "I'll call at 4", said at 5.
        due += dt.timedelta(days=1)
    return due


def find_day(text: str, today: dt.date) -> dt.date | None:
    found = DAY.search(text)
    if not found:
        return None
    if found["weekday"]:
        ahead = (DAYS.index(found["weekday"].lower()) - today.weekday()) % 7 or 7
        return today + dt.timedelta(days=ahead)
    if month := found["mo1"] or found["mo2"]:
        try:
            day = dt.date(today.year, MONTHS.index(month[:3].lower()) + 1, int(found["d1"] or found["d2"]))
        except ValueError:
            return None
        return day if day >= today else day.replace(year=today.year + 1)
    return today + dt.timedelta(days=2 if found["after"] else 1 if found["tomorrow"] else 7 if found["week"] else 0)


def read_clock(clock: re.Match, part: re.Match | None) -> tuple[int, int]:
    if clock["noon"]:
        return 12, 0
    hour, minute = int(clock["h1"] or clock["h2"]), int(clock["n1"] or clock["n2"] or 0)
    half = (clock["m1"] or "").lower() or (("a" if part[1].lower() == "morning" else "p") if part else "")
    if not half and hour < 8:  # Nobody means 4 in the morning.
        half = "p"
    if half and hour <= 12:
        hour = hour % 12 + (12 if half == "p" else 0)
    return hour, minute


# ---------- promises ----------

PROMISE = re.compile(r"\b(?:i|we)(?:['\u2019]ll| will| shall|['\u2019]m going to| am going to)\s+(?:definitely |also |personally )?"
                     r"(?P<act>(?:call|ring|phone|send|share|email|mail|message|text|check|confirm|remind|get back|follow up|arrange|book|update|meet|let you know)\b.*)", re.I)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def promises(text: str) -> list[str]:
    """The sentences in which the office promised to do something."""
    return [s for s in sentences(text) if PROMISE.search(s)]


def task_from(sentence: str) -> str:
    """"I'll call you tomorrow at 4 PM about the scholarship." becomes "Call about the scholarship"."""
    found = PROMISE.search(sentence)
    text = found["act"] if found else sentence
    for pattern in (SOON, CLOCK, DAY, PART):
        text = pattern.sub(" ", text)
    text = re.sub(r"\b(call|ring|phone|send|email|message|text|remind|update|meet) you\b", r"\1", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" .,!?")
    if re.fullmatch(r"call|ring|phone|email|message|text|meet|remind|update", text, re.I):
        text += " the student"
    return (text[:1].upper() + text[1:])[:200] or "Follow up"
