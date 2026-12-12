"""Email: an outbox of messages to send, and addresses that must not get non-transactional mail.

Revision ID: 0050
Revises: 0049

Additive only. email_outbox holds each message until a provider accepts it (retried with backoff, then given up);
email_suppressions holds addresses that unsubscribed or bounced for good.
"""

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE email_outbox (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            kind            TEXT NOT NULL,
            recipient_email TEXT NOT NULL,
            subject         TEXT NOT NULL,
            body_text       TEXT NOT NULL,
            body_html       TEXT,
            category        TEXT NOT NULL
                CONSTRAINT email_outbox_category_check CHECK (category IN ('transactional','alert','digest')),
            status          TEXT NOT NULL DEFAULT 'pending'
                CONSTRAINT email_outbox_status_check CHECK (status IN ('pending','sent','failed','given_up','suppressed')),
            attempts        INTEGER NOT NULL DEFAULT 0,
            next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_error      TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            sent_at         TIMESTAMPTZ,
            dedupe_key      TEXT UNIQUE,
            project_id      TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
            org_id          UUID REFERENCES organisations(org_id) ON DELETE SET NULL
        )""")
    op.execute("CREATE INDEX idx_email_outbox_due ON email_outbox (next_attempt_at) WHERE status IN ('pending','failed')")
    op.execute("CREATE INDEX idx_email_outbox_sent ON email_outbox (sent_at)")
    op.execute("""
        CREATE TABLE email_suppressions (
            email           TEXT NOT NULL,
            category        TEXT NOT NULL,
            unsubscribed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            reason          TEXT NOT NULL DEFAULT 'unsubscribed',
            PRIMARY KEY (email, category)
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE email_suppressions")
    op.execute("DROP TABLE email_outbox")
