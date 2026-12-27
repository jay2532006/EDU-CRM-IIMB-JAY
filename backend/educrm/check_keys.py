"""Checks the outside services with synthetic text. Never prints a key."""

import asyncio
import time

import httpx
from livekit import api as livekit

from . import gemini as google
from . import settings

SAMPLE = "Student: What is the hostel fee?\nCounsellor: I'll call tomorrow at 4."
SCHEMA = {"type": "object", "properties": {"promises": {"type": "array", "items": {"type": "string"}}}, "required": ["promises"]}


def gemini(config: dict[str, str]) -> str:
    if config.get("AI_MODE") == "rules":
        return "SKIP  AI_MODE=rules, nothing is sent to Google"
    if not config.get("GEMINI_API_KEY"):
        return "MISSING  GEMINI_API_KEY is empty in .env"
    model, headers = config["GEMINI_MODEL"], {"x-goog-api-key": config["GEMINI_API_KEY"]}
    with httpx.Client(headers=headers, timeout=15) as client:
        found = client.get(f"{google.URL}/models/{model}")
        if found.status_code != 200:
            return f"FAIL  {model}: HTTP {found.status_code} {found.json().get('error', {}).get('status', '')}"
    began = time.monotonic()
    try:
        promises = google.ask(config, "List the promises the counsellor made.", SAMPLE, SCHEMA, seconds=15)["promises"]
    except Exception as error:
        return f"FAIL  {model} is listed but refused a request: {type(error).__name__}"
    took = time.monotonic() - began
    return f"OK    {model} available, JSON valid, {len(promises)} promise found, {took:.1f}s (limit 5s)"


async def livekit_cloud(config: dict[str, str]) -> str:
    keys = ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
    if missing := [k for k in keys if not config.get(k)]:
        return f"MISSING  {', '.join(missing)} empty in .env"
    try:
        async with livekit.LiveKitAPI(*(config[k] for k in keys)) as client:
            await client.room.list_rooms(livekit.ListRoomsRequest())
        return "OK    LiveKit Cloud accepted the key"
    except Exception as error:
        return f"FAIL  LiveKit Cloud: {type(error).__name__}"


if __name__ == "__main__":
    config = settings.load("api")
    print("Gemini   ", gemini(config))
    print("LiveKit  ", asyncio.run(livekit_cloud(config)))
