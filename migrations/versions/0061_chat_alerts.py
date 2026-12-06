"""Slack or Teams heads-ups for a company: the encrypted webhook address and a once-only post log.

Revision ID: 0061
Revises: 0060

org_chat_channels: one row per company. url_encrypted is the incoming-webhook address, encrypted like other alert secrets; url_last4 is the
only part ever shown. fail_count counts failed posts in a row; last_error is a plain-words reason (never the address).
org_chat_posts: one row per heads-up posted (or tried): org, a key made from kind, group and week, so each heads-up is posted once.
Rows hold a kind and a group id only: no person, no figures. Downgrade drops both tables.
"""

from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE org_chat_channels (
            org_id       UUID PRIMARY KEY REFERENCES organisations(org_id) ON DELETE CASCADE,
            service      TEXT NOT NULL CONSTRAINT org_chat_channels_service_check CHECK (service IN ('slack','teams')),
            url_encrypted TEXT NOT NULL,
            url_last4    TEXT NOT NULL,
            fail_count   INTEGER NOT NULL DEFAULT 0,
            last_error   TEXT,
            last_ok_at   TIMESTAMPTZ,
            baseline_at  TIMESTAMPTZ,
            connected_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
            connected_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE org_chat_posts (
            org_id       UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
            alert_key    TEXT NOT NULL,
            status       TEXT NOT NULL CONSTRAINT org_chat_posts_status_check CHECK (status IN ('pending','sent','failed','skipped')),
            attempts     INTEGER NOT NULL DEFAULT 0,
            last_attempt_at TIMESTAMPTZ,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (org_id, alert_key)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE org_chat_posts")
    op.execute("DROP TABLE org_chat_channels")
