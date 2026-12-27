"""Leads, pipeline, timeline, follow-ups, consent and possible duplicates."""

from alembic import op

revision = "0002"
down_revision = "0001"

TABLES = """
ALTER TABLE crm.users
    ADD courses text[] NOT NULL DEFAULT '{}',
    ADD languages text[] NOT NULL DEFAULT '{}',
    ADD on_shift boolean NOT NULL DEFAULT true,
    ADD capacity integer NOT NULL DEFAULT 25 CHECK (capacity > 0);

ALTER TABLE crm.students
    ADD language text NOT NULL DEFAULT 'English',
    ADD is_provisional boolean NOT NULL DEFAULT false,
    ADD merged_into uuid REFERENCES crm.students CHECK (merged_into <> id);

CREATE TABLE crm.leads (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL UNIQUE REFERENCES crm.students,
    stage text NOT NULL CHECK (stage IN ('New', 'Contacted', 'Qualified', 'Counselling', 'Applied', 'Confirmed', 'Lost')),
    source text NOT NULL,
    deadline date,
    application text NOT NULL CHECK (application IN ('not_started', 'incomplete', 'complete')),
    created_at timestamptz NOT NULL
);

CREATE TABLE crm.pipeline_events (
    id uuid PRIMARY KEY,
    lead_id uuid NOT NULL REFERENCES crm.leads,
    from_stage text,
    to_stage text NOT NULL,
    user_id uuid REFERENCES crm.users,
    reason text,
    at timestamptz NOT NULL
);
CREATE INDEX ON crm.pipeline_events (lead_id);

CREATE TABLE crm.communication_events (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    channel text NOT NULL CHECK (channel IN ('call', 'whatsapp', 'sms', 'email', 'webchat', 'video', 'walkin', 'note')),
    direction text NOT NULL CHECK (direction IN ('inbound', 'outbound', 'internal')),
    type text NOT NULL,
    content text NOT NULL,
    at timestamptz NOT NULL,
    provider text NOT NULL,
    provider_event_id text NOT NULL,
    status text NOT NULL,
    is_simulated boolean NOT NULL,
    user_id uuid REFERENCES crm.users,
    UNIQUE (provider, provider_event_id)
);
CREATE INDEX ON crm.communication_events (student_id, at);

CREATE TABLE crm.followups (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    user_id uuid NOT NULL REFERENCES crm.users,
    what text NOT NULL,
    due_at timestamptz NOT NULL,
    promised boolean NOT NULL,
    source_event_id uuid REFERENCES crm.communication_events,
    done_at timestamptz,
    created_at timestamptz NOT NULL
);
CREATE INDEX ON crm.followups (student_id);

CREATE TABLE crm.consent_records (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    channel text NOT NULL,
    granted boolean NOT NULL,
    source text NOT NULL,
    at timestamptz NOT NULL
);
CREATE INDEX ON crm.consent_records (student_id);

CREATE TABLE crm.match_reviews (
    id uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES crm.students,
    candidate_ids uuid[] NOT NULL,
    status text NOT NULL CHECK (status IN ('open', 'same', 'different')),
    decided_by uuid REFERENCES crm.users,
    created_at timestamptz NOT NULL
);
"""

GRANTS = """
GRANT SELECT, INSERT, UPDATE ON crm.leads, crm.communication_events, crm.followups, crm.consent_records, crm.match_reviews TO educrm_api;
GRANT SELECT, INSERT ON crm.pipeline_events TO educrm_api;
GRANT DELETE ON vault.student_contacts TO educrm_broker;
"""


def upgrade() -> None:
    op.execute(TABLES)
    op.execute(GRANTS)
