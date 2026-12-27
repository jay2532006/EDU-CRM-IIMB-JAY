"""Recovery, briefs, security alerts and the cost page."""

from alembic import op

revision = "0004"
down_revision = "0003"

TABLES = """
-- A lead about to be lost that somebody reached. The queue itself is worked out from the timeline.
CREATE TABLE crm.recoveries (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    user_id uuid NOT NULL REFERENCES crm.users,
    score integer NOT NULL,
    at timestamptz NOT NULL
);
CREATE INDEX ON crm.recoveries (at);

-- Kept until the student's timeline gets a newer event than event_id.
CREATE TABLE crm.ai_briefs (
    student_id uuid PRIMARY KEY REFERENCES crm.students,
    event_id uuid NOT NULL REFERENCES crm.communication_events,
    content jsonb NOT NULL,
    made_at timestamptz NOT NULL
);

CREATE TABLE crm.security_alerts (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES crm.users,
    score integer NOT NULL,
    signals text[] NOT NULL,
    locked boolean NOT NULL,
    at timestamptz NOT NULL,
    closed_at timestamptz,
    closed_by uuid REFERENCES crm.users,
    closed_reason text
);
CREATE UNIQUE INDEX one_open_alert ON crm.security_alerts (user_id) WHERE closed_at IS NULL;

-- Only the numbers somebody changed. The defaults are in cost.py.
CREATE TABLE crm.cost_assumptions (
    key text PRIMARY KEY,
    value double precision NOT NULL,
    user_id uuid NOT NULL REFERENCES crm.users,
    at timestamptz NOT NULL
);
CREATE INDEX ON crm.audit_events (user_id, at);
"""

GRANTS = """
GRANT SELECT, INSERT, UPDATE ON crm.recoveries, crm.ai_briefs, crm.security_alerts, crm.cost_assumptions TO educrm_api;
GRANT DELETE ON crm.cost_assumptions TO educrm_api;
"""


def upgrade() -> None:
    op.execute(TABLES)
    op.execute(GRANTS)
