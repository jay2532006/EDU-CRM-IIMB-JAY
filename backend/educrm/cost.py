"""What EduCRM would cost per counsellor seat per month, with prices for real providers."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import core
from .core import Who, role
from .models import CostAssumption

router = APIRouter()
GST = 18  # per cent
LEVELS = ("low", "medium", "high")


@dataclass(frozen=True)
class Item:
    label: str
    unit: str
    default: float
    top: float
    least: float = 0


ASSUMPTIONS = {
    "seats": Item("Counsellor seats", "people", 30, 1000, 1),
    "fixed": Item("Fixed cost, such as the server and phone numbers", "₹ a month for everyone", 7150, 10_000_000),
    "voice_low": Item("Call minutes, low use", "a month per seat", 150, 20_000),
    "voice_medium": Item("Call minutes, medium use", "a month per seat", 600, 20_000),
    "voice_high": Item("Call minutes, high use", "a month per seat", 1200, 20_000),
    "browser_share": Item("Calls made in the browser", "% of call minutes", 50, 100),
    "voice_rate": Item("Phone call", "₹ a minute", 0.80, 100),
    "call_data": Item("Data in a browser call, mostly voice", "MB a minute per person", 5, 100),
    "sms": Item("SMS", "a month per seat", 100, 100_000),
    "sms_rate": Item("SMS price", "₹ each", 0.20, 100),
    "wa_utility": Item("WhatsApp updates", "a month per seat", 150, 100_000),
    "wa_marketing": Item("WhatsApp marketing", "a month per seat", 20, 100_000),
    "wa_service": Item("WhatsApp replies", "a month per seat", 300, 100_000),
    "wa_numbers": Item("WhatsApp numbers", "for everyone", 1, 100, 1),
    "briefs": Item("AI briefs", "a month per seat", 400, 100_000),
    "tokens_in": Item("Text sent for a brief", "tokens", 1500, 100_000),
    "tokens_out": Item("Text returned for a brief", "tokens", 400, 100_000),
    "rupees": Item("One US dollar", "₹", 92.89, 1000, 1),
}

# Read from the official pages on Dec 27, 2026.
WA_UTILITY, WA_MARKETING, WA_SERVICE, WA_FREE = 0.115, 0.8631, 0.115, 1000  # ₹ each; free replies per number.
TOKENS_IN, TOKENS_OUT = 0.30, 2.50  # Dollars per million.
FREE_MINUTES, FREE_GB = 5_000, 50
SHIP, SHIP_MINUTES, SHIP_GB, EXTRA_MINUTE, EXTRA_GB = 50, 150_000, 250, 0.0005, 0.12  # Dollars.
PUBLISHED = (
    ("WhatsApp update", "₹0.115 each", "Meta"),
    ("WhatsApp marketing", "₹0.8631 each", "Meta"),
    ("WhatsApp reply", "First 1,000 per number each month free, then ₹0.115", "Meta"),
    ("Gemini 3.5 Flash-Lite, paid tier", "$0.30 per million tokens sent, $2.50 per million returned", "Google"),
    ("LiveKit Cloud, free plan", "Up to 5,000 participant minutes and 50 GB a month", "LiveKit"),
    ("LiveKit Cloud, Ship plan", "$50 a month with 150,000 minutes and 250 GB, then $0.0005 a minute and $0.12 per GB", "LiveKit"),
)


def media_dollars(minutes: float, gigabytes: float) -> float:
    """LiveKit Cloud for one month. The Ship plan starts when either free limit is passed."""
    if minutes <= FREE_MINUTES and gigabytes <= FREE_GB:
        return 0
    return SHIP + max(0, minutes - SHIP_MINUTES) * EXTRA_MINUTE + max(0, gigabytes - SHIP_GB) * EXTRA_GB


def calls(v: dict, minutes: float, share: float) -> tuple[float, float]:
    """₹ per seat for phone minutes and for browser minutes. `share` is the part made in the browser, 0 to 1."""
    people_minutes = minutes * share * v["seats"] * 2  # Two people in each call.
    return minutes * (1 - share) * v["voice_rate"], media_dollars(people_minutes, people_minutes * v["call_data"] / 1024) * v["rupees"] / v["seats"]


def per_seat(v: dict, level: str) -> dict:
    """₹ per seat per month before GST."""
    minutes = v[f"voice_{level}"]
    phone, browser = calls(v, minutes, v["browser_share"] / 100)
    replies = max(0, v["wa_service"] * v["seats"] - v["wa_numbers"] * WA_FREE) / v["seats"]
    lines = {"Fixed cost": v["fixed"] / v["seats"], "Phone calls": phone, "Browser calls": browser, "SMS": v["sms"] * v["sms_rate"],
             "WhatsApp": v["wa_utility"] * WA_UTILITY + v["wa_marketing"] * WA_MARKETING + replies * WA_SERVICE,
             "AI briefs": v["briefs"] * (v["tokens_in"] * TOKENS_IN + v["tokens_out"] * TOKENS_OUT) / 1_000_000 * v["rupees"]}
    return {"level": level, "minutes": minutes, "lines": lines, "total": sum(lines.values()),
            "calls": {"phone": sum(calls(v, minutes, 0)), "now": phone + browser, "browser": sum(calls(v, minutes, 1))}}


def sheet(db: Session) -> dict:
    changed = {c.key: c.value for c in db.scalars(select(CostAssumption)) if c.key in ASSUMPTIONS}
    values = {k: changed.get(k, i.default) for k, i in ASSUMPTIONS.items()}
    return {"gst": GST, "levels": [per_seat(values, level) for level in LEVELS],
            "assumptions": [{"key": k, "label": i.label, "unit": i.unit, "value": values[k], "default": i.default, "least": i.least, "top": i.top} for k, i in ASSUMPTIONS.items()],
            "published": [{"label": label, "price": price, "by": by} for label, price, by in PUBLISHED]}


@router.get("/api/cost")
def read(who: Who = role("manager")) -> dict:
    with Session(core.engine) as db:
        return sheet(db)


class Change(BaseModel):
    key: str | None = None  # Empty puts every default back.
    value: Annotated[float, Field(allow_inf_nan=False)] = 0


@router.post("/api/cost")
def change(body: Change, who: Who = role("manager")) -> dict:
    item = ASSUMPTIONS.get(body.key or "")
    if body.key and not item:
        raise HTTPException(404, "No such assumption.")
    if item and not item.least <= body.value <= item.top:
        raise HTTPException(422, f"{item.label}: enter a number from {item.least:g} to {item.top:,.0f}.")
    with Session(core.engine) as db:
        if item:
            db.merge(CostAssumption(key=body.key, value=body.value, user_id=who.user.id, at=core.now()))
        else:
            db.execute(delete(CostAssumption))
        who.log("cost.change", "allowed", f"{item.label}: {body.value:g}." if item else "Defaults restored.")
        db.commit()
        return sheet(db)
