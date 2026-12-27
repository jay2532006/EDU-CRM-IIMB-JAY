"""Each process loads only the settings it is allowed to see."""

import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local"
SECRETS = LOCAL / "secrets"

# Tests set this, so they never touch the demo data.
DATABASE = os.environ.get("EDUCRM_DB", "educrm")
CHECKPOINTS = LOCAL / f"audit-checkpoints-{DATABASE}.jsonl"

API_PORT, BROKER_PORT, PG_PORT = 8001, 8002, 5433
PUBLIC_PORT, OFFICE_PORT, TUNNEL_METRICS_PORT = 8080, 8443, 20241
MAILPIT_PORT, MAILPIT_SMTP_PORT = 8025, 1025

# Keys each process may read from the shared .env file.
ALLOWED = {
    "api": ("AI_MODE", "GEMINI_", "LIVEKIT_", "OFFICE_CIDRS"),
    "broker": ("SMTP_", "IMAP_", "TEST_RECIPIENTS"),
}


def load(process: str) -> dict[str, str]:
    shared = {k: v or "" for k, v in dotenv_values(ROOT / ".env").items() if k.startswith(ALLOWED[process])}
    own = dotenv_values(SECRETS / f"{process}.env")
    if not own:
        raise SystemExit(f"No secrets for {process}. Run setup.ps1 first.")
    return shared | own


def database_url(user: str, password: str, database: str = DATABASE) -> str:
    return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{PG_PORT}/{database}"
