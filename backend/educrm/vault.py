"""Contact encryption and matching. Only the broker process and the seed script use this."""

import base64
import hashlib
import hmac
import os
import re
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Connection, text


class InvalidContact(ValueError):
    """Carries no value, so it is safe to log."""


def normalise(kind: str, value: str) -> str:
    if kind == "email":
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise InvalidContact("That is not a valid email address.")
        return value
    # Own rule, because the demo's impossible +91 00000 range is rejected by phone libraries.
    digits = "".join(str(int(c)) for c in value if c.isdecimal())
    international = value.strip().startswith("+")
    if not international and digits.startswith("00") and len(digits) > 10:
        international, digits = True, digits[2:]
    if not international:
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10:
            digits = "91" + digits
        elif not (len(digits) == 12 and digits.startswith("91")):
            raise InvalidContact("That is not a valid phone number.")
    if not 8 <= len(digits) <= 15 or (digits.startswith("91") and len(digits) != 12):
        raise InvalidContact("That is not a valid phone number.")
    return "+" + digits


def mask(kind: str, normal: str) -> str:
    if kind == "phone":
        return f"•••••• {normal[-4:]}"
    name, domain = normal.split("@")
    return f"{name[0]}•••@{domain[0]}•••.{domain.rsplit('.', 1)[1]}"


class Vault:
    def __init__(self, config: dict[str, str]):
        self._cipher = AESGCM(base64.b64decode(config["VAULT_KEY"]))
        self._match_secret = bytes.fromhex(config["VAULT_MATCH_KEY"])

    def match_key(self, kind: str, normal: str) -> bytes:
        return hmac.digest(self._match_secret, f"{kind}:{normal}".encode(), hashlib.sha256)

    def store(self, db: Connection, student_id: uuid.UUID, kind: str, value: str, verified: bool) -> str:
        """Encrypts a contact, links it to a student, and returns only the masked form."""
        normal = normalise(kind, value)
        contact_id, nonce = uuid.uuid4(), os.urandom(12)
        # The row id is bound in, so a ciphertext copied to another row will not decrypt.
        row = db.execute(text("""
            INSERT INTO vault.contacts (id, kind, nonce, ciphertext, match_key, verified)
            VALUES (:id, :kind, :nonce, :ciphertext, :match_key, :verified)
            ON CONFLICT (match_key) DO UPDATE SET verified = vault.contacts.verified OR excluded.verified
            RETURNING id"""), {
            "id": contact_id, "kind": kind, "nonce": nonce, "verified": verified,
            "ciphertext": self._cipher.encrypt(nonce, normal.encode(), contact_id.bytes),
            "match_key": self.match_key(kind, normal)}).scalar_one()
        db.execute(text("INSERT INTO vault.student_contacts VALUES (:s, :c) ON CONFLICT DO NOTHING"), {"s": student_id, "c": row})
        return mask(kind, normal)

    def holders(self, db: Connection, kind: str, value: str) -> set[uuid.UUID]:
        """Everyone who shares this contact."""
        return set(db.execute(text("""
            SELECT s.student_id FROM vault.student_contacts s JOIN vault.contacts c ON c.id = s.contact_id
            WHERE c.match_key = :key"""), {"key": self.match_key(kind, normalise(kind, value))}).scalars())

    def move(self, db: Connection, source: uuid.UUID, target: uuid.UUID) -> None:
        """Gives one student's contacts to another."""
        ids = {"source": source, "target": target}
        db.execute(text("""INSERT INTO vault.student_contacts SELECT :target, contact_id FROM vault.student_contacts
                           WHERE student_id = :source ON CONFLICT DO NOTHING"""), ids)
        db.execute(text("DELETE FROM vault.student_contacts WHERE student_id = :source"), ids)

    def contact_of(self, db: Connection, student_id: uuid.UUID, kind: str) -> str | None:
        """The contact to use for sending: a proven one first, then the newest. Never return this from an endpoint."""
        row = db.execute(text("""SELECT c.id FROM vault.contacts c JOIN vault.student_contacts s ON s.contact_id = c.id
            WHERE s.student_id = :s AND c.kind = :kind ORDER BY c.verified DESC, c.created_at DESC LIMIT 1"""), {"s": student_id, "kind": kind}).scalar()
        return self.reveal(db, row) if row else None

    def reveal(self, db: Connection, contact_id: uuid.UUID) -> str:
        """For sending inside the broker. Never return this from an endpoint."""
        row = db.execute(text("SELECT nonce, ciphertext FROM vault.contacts WHERE id = :id"), {"id": contact_id}).one()
        return self._cipher.decrypt(row.nonce, row.ciphertext, contact_id.bytes).decode()
