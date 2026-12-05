"""The owner's request for Small company mode, and the wait for everyone to accept the new notice.

Revision ID: 0057
Revises: 0056

org_privacy_changes: one row per request to change the privacy mode. status 'pending' (waiting for people to accept the new notice, or for
the grace days to pass), 'active' (took effect) or 'cancelled'. At most one pending row per company. It holds ids and labels only.
organisations.small_mode_grace_days: how many days the owner lets the wait run before Small company mode starts anyway (0 = strict:
everyone must accept first). Downgrade drops both; the mode itself stays in organisations (0054).
"""

from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE org_privacy_changes (
            change_id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id                  UUID NOT NULL REFERENCES organisations(org_id),
            changed_by              UUID REFERENCES users(user_id) ON DELETE SET NULL,
            from_mode               TEXT NOT NULL CONSTRAINT org_privacy_changes_from_check CHECK (from_mode IN ('protected','small')),
            to_mode                 TEXT NOT NULL CONSTRAINT org_privacy_changes_to_check CHECK (to_mode IN ('protected','small')),
            min_group               SMALLINT NOT NULL CONSTRAINT org_privacy_changes_k_check CHECK (min_group >= 3),
            grace_days              SMALLINT NOT NULL DEFAULT 0 CONSTRAINT org_privacy_changes_grace_check CHECK (grace_days BETWEEN 0 AND 14),
            notice_version_required TEXT NOT NULL,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            effective_at            TIMESTAMPTZ,
            status                  TEXT NOT NULL DEFAULT 'pending' CONSTRAINT org_privacy_changes_status_check CHECK (status IN ('pending','active','cancelled'))
        )""")
    op.execute("CREATE UNIQUE INDEX uq_org_privacy_changes_pending ON org_privacy_changes (org_id) WHERE status = 'pending'")
    op.execute("CREATE INDEX idx_org_privacy_changes_org ON org_privacy_changes (org_id, created_at DESC)")
    op.execute("ALTER TABLE organisations ADD COLUMN small_mode_grace_days SMALLINT NOT NULL DEFAULT 0 "
               "CONSTRAINT organisations_grace_days_check CHECK (small_mode_grace_days BETWEEN 0 AND 14)")


def downgrade() -> None:
    op.execute("ALTER TABLE organisations DROP COLUMN small_mode_grace_days")
    op.execute("DROP TABLE org_privacy_changes")
