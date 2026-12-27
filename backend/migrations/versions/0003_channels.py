"""Web chats and calls."""

from alembic import op

revision = "0003"
down_revision = "0002"

TABLES = """
CREATE TABLE crm.chat_sessions (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    token_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX ON crm.chat_sessions (student_id);

-- A visitor sees only what belongs to the visitor's own chat, whatever the record is joined with later.
ALTER TABLE crm.communication_events ADD chat_id uuid REFERENCES crm.chat_sessions;
CREATE INDEX ON crm.communication_events (chat_id);

CREATE TABLE crm.call_sessions (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    user_id uuid NOT NULL REFERENCES crm.users,
    event_id uuid NOT NULL REFERENCES crm.communication_events,
    kind text NOT NULL CHECK (kind IN ('call', 'video')),
    room text NOT NULL UNIQUE,
    link_hash text NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    joined_at timestamptz,
    ended_at timestamptz,
    created_at timestamptz NOT NULL
);
"""

GRANTS = "GRANT SELECT, INSERT, UPDATE ON crm.chat_sessions, crm.call_sessions TO educrm_api;"


def upgrade() -> None:
    op.execute(TABLES)
    op.execute(GRANTS)
