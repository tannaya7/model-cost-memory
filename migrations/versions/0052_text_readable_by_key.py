"""A project key can read stored text only if its project allows it (the key-text fix, option A in docs/automations/fix_privacy_key_text.md).

Revision ID: 0052
Revises: 0051

Why: an admin or owner of a company cannot read prompt and answer text in the app, but could replace a project key, receive the new
one and read text with it. From now on a key of a COMPANY project reads stored text only when the project's text_readable_by_key is on
(an audited setting only an admin or owner of the project can change). Keys can still write text. Personal projects are unchanged:
the person is the only reader and holds the key.

GRANDFATHERING DECISION (visible on purpose): every company project that exists when this runs gets key_text_grandfathered = true, so its
CURRENT key keeps reading text exactly as before and nothing breaks on upgrade. The first time that project's key is replaced (by
anyone, including an admin), key_text_grandfathered becomes false, and the new key cannot read text unless text_readable_by_key is on.
Switching text_readable_by_key off also ends the grandfathering. New projects start with both false. The owner can end every
grandfathered case at once by replacing the keys or by switching the setting off; the grandfather flag is the list of projects not yet covered.
Downgrade drops the two columns (keys then read text again, as before 0052).
"""

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE projects ADD COLUMN text_readable_by_key BOOLEAN NOT NULL DEFAULT false")
    op.execute("ALTER TABLE projects ADD COLUMN key_text_grandfathered BOOLEAN NOT NULL DEFAULT false")
    op.execute("UPDATE projects SET key_text_grandfathered = true WHERE organisation_id IS NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN key_text_grandfathered")
    op.execute("ALTER TABLE projects DROP COLUMN text_readable_by_key")
