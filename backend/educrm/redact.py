"""Finds phone numbers and emails in text, hides them, and keeps them out of logs."""

import logging
import re

HIDDEN = "[contact hidden]"

EMAIL = r"[A-Za-z0-9._%+\-]+\s?@\s?[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+"
GAP = r"[\s.\-()\u2010-\u2015]{0,3}"
# "(?!:\d)" leaves times such as 2026-12-27 14:19 alone.
# Ten digits with any spacing, with or without a country prefix; or any other number written with a plus sign.
PHONE = rf"(?<!\d)(?:(?:\+|00)?{GAP}91{GAP}|0{GAP})?\(?\d(?:{GAP}\d){{9}}(?!\d|:\d)|\+{GAP}\d(?:{GAP}\d){{7,14}}(?!\d)"
CONTACT = re.compile(rf"(?P<email>{EMAIL})|(?P<phone>{PHONE})")


def redact(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Returns the safe text, and each contact found as (kind, raw value)."""
    found = [(m.lastgroup, m.group()) for m in CONTACT.finditer(text)]
    return CONTACT.sub(HIDDEN, text), found


class SafeFormatter(logging.Formatter):
    """Last line of defence: whatever reaches a log, tracebacks included, is redacted."""

    def formatException(self, info) -> str:
        return redact(super().formatException(info))[0]

    def formatMessage(self, record) -> str:
        record.message = redact(record.message)[0]
        return super().formatMessage(record)


def set_up_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(SafeFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for noisy in ("httpx", "uvicorn.error"):  # uvicorn logs WebSocket addresses with their query strings.
        logging.getLogger(noisy).setLevel(logging.WARNING)
