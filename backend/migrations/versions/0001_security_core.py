"""Staff, devices, sessions, students, audit chain and the contact vault."""

from alembic import op

revision = "0001"
down_revision = None

TABLES = """
CREATE TABLE crm.teams (id uuid PRIMARY KEY, name text NOT NULL UNIQUE);

CREATE TABLE crm.users (
    id uuid PRIMARY KEY,
    username text NOT NULL UNIQUE,
    name text NOT NULL,
    role text NOT NULL CHECK (role IN ('counsellor', 'team_lead', 'manager')),
    team_id uuid REFERENCES crm.teams,
    password_hash text NOT NULL,
    active boolean NOT NULL,
    CHECK (role = 'manager' OR team_id IS NOT NULL)
);

CREATE TABLE crm.devices (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    fingerprint text NOT NULL UNIQUE,
    status text NOT NULL CHECK (status IN ('pending', 'approved', 'revoked')),
    created_at timestamptz NOT NULL,
    decided_by uuid REFERENCES crm.users
);

CREATE TABLE crm.sessions (
    id uuid PRIMARY KEY,
    token_hash text NOT NULL UNIQUE,
    user_id uuid NOT NULL REFERENCES crm.users,
    device_id uuid NOT NULL REFERENCES crm.devices,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    ended_at timestamptz,
    locked_at timestamptz,
    lock_reason text
);
CREATE INDEX ON crm.sessions (user_id);

CREATE TABLE crm.students (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    course text NOT NULL,
    phone_masked text,
    email_masked text,
    is_minor boolean NOT NULL,
    guardian_consent boolean NOT NULL,
    is_synthetic boolean NOT NULL,
    delete_after timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE crm.assignments (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    user_id uuid NOT NULL REFERENCES crm.users,
    assigned_by uuid REFERENCES crm.users,
    reason text NOT NULL,
    created_at timestamptz NOT NULL,
    ended_at timestamptz
);
CREATE UNIQUE INDEX one_current_assignment ON crm.assignments (student_id) WHERE ended_at IS NULL;
CREATE INDEX ON crm.assignments (user_id) WHERE ended_at IS NULL;

CREATE TABLE crm.audit_events (
    id bigint PRIMARY KEY,
    at timestamptz NOT NULL,
    user_id uuid,
    device_id uuid,
    session_id uuid,
    student_id uuid,
    action text NOT NULL,
    decision text NOT NULL CHECK (decision IN ('allowed', 'refused')),
    reason text NOT NULL,
    ip text NOT NULL,
    details jsonb NOT NULL,
    prev_hash text NOT NULL,
    hash text NOT NULL
);
CREATE INDEX ON crm.audit_events (user_id, id);

CREATE TABLE vault.contacts (
    id uuid PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('phone', 'email')),
    nonce bytea NOT NULL,
    ciphertext bytea NOT NULL,
    match_key bytea NOT NULL UNIQUE,
    verified boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE vault.student_contacts (
    student_id uuid NOT NULL,
    contact_id uuid NOT NULL REFERENCES vault.contacts ON DELETE CASCADE,
    PRIMARY KEY (student_id, contact_id)
);
"""

# The api can add to the audit log and read it. It can never change or remove a row.
GRANTS = """
GRANT SELECT ON crm.teams, crm.users TO educrm_api;
GRANT SELECT, INSERT, UPDATE ON crm.devices, crm.sessions, crm.students, crm.assignments TO educrm_api;
GRANT SELECT, INSERT ON crm.audit_events TO educrm_api;
GRANT SELECT, INSERT, UPDATE ON vault.contacts TO educrm_broker;
GRANT SELECT, INSERT ON vault.student_contacts TO educrm_broker;
"""


def upgrade() -> None:
    op.execute(TABLES)
    op.execute(GRANTS)
