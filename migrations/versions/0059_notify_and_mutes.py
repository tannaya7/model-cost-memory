"""In-app heads-up settings per company, and snoozed or muted heads-ups.

Revision ID: 0059
Revises: 0058

org_notification_settings: one row per company. kinds_off lists the heads-up kinds the company turned off (a kind not listed is on); digest
is how the company wants a summary: 'off', 'daily' or 'weekly' (shown in the app only; nothing is emailed).
org_alert_mutes: mode 'snooze' = one heads-up (a kind, in one group or company-wide) hidden until `until`; mode 'mute' = a whole kind hidden
for the company until someone un-mutes it (until is NULL). Rows hold a kind, a group id and times only: no person, no figures.
Downgrade drops both tables.
"""

from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE org_notification_settings (
            org_id     UUID PRIMARY KEY REFERENCES organisations(org_id) ON DELETE CASCADE,
            kinds_off  JSONB NOT NULL DEFAULT '[]'::jsonb,
            digest     TEXT NOT NULL DEFAULT 'off' CONSTRAINT org_notification_settings_digest_check CHECK (digest IN ('off','daily','weekly')),
            updated_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE org_alert_mutes (
            mute_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id     UUID NOT NULL REFERENCES organisations(org_id) ON DELETE CASCADE,
            kind       TEXT NOT NULL,
            group_id   UUID REFERENCES teams(team_id) ON DELETE CASCADE,
            mode       TEXT NOT NULL CONSTRAINT org_alert_mutes_mode_check CHECK (mode IN ('snooze','mute')),
            until      TIMESTAMPTZ,
            created_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT org_alert_mutes_until_check CHECK ((mode = 'snooze') = (until IS NOT NULL))
        )""")
    op.execute("CREATE UNIQUE INDEX uq_org_alert_mutes ON org_alert_mutes (org_id, kind, mode, COALESCE(group_id, '00000000-0000-0000-0000-000000000000'::uuid))")


def downgrade() -> None:
    op.execute("DROP TABLE org_alert_mutes")
    op.execute("DROP TABLE org_notification_settings")
