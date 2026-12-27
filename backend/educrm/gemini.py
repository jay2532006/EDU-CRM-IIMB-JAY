"""The only place that talks to Google. Whatever comes in here leaves the office, so callers pass redacted text only."""

import asyncio
import json

import httpx

URL = "https://generativelanguage.googleapis.com/v1beta"
SECONDS = 5


async def _post(key: str, body: dict) -> dict:
    async with httpx.AsyncClient(timeout=SECONDS) as client:
        reply = await client.post(f"{URL}/interactions", headers={"x-goog-api-key": key, "Api-Revision": "2026-05-20"}, json=body)
        reply.raise_for_status()
        return reply.json()


def ask(config: dict[str, str], instruction: str, text: str, schema: dict, seconds: float = SECONDS) -> dict:
    """One question, one JSON answer. Raises on any failure or after `seconds` in total."""
    body = {"model": config["GEMINI_MODEL"], "store": False,  # Google keeps requests for days unless told not to.
            "system_instruction": instruction, "input": text,
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}}

    async def limited() -> dict:
        async with asyncio.timeout(seconds):
            return await _post(config["GEMINI_API_KEY"], body)

    reply = asyncio.run(limited())
    return json.loads("".join(part["text"] for step in reply["steps"] if step["type"] == "model_output"
                              for part in step["content"] if part["type"] == "text"))
