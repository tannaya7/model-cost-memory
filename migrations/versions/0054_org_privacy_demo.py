"""Company privacy mode, join-command markers and the seat project kind.

Revision ID: 0054
Revises: 0053

organisations: privacy_mode ('protected' default, or 'small'), min_group (5 default, never below 3), who switched small mode on and when,
is_synthetic (true only for the invented sample company). memberships: connected_at, counted_via_join_at. projects: kind ('normal' or 'seat').
Defaults only: every existing company stays Protected with a minimum of 5. Downgrade drops the columns.
"""

from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE organisations ADD COLUMN privacy_mode TEXT NOT NULL DEFAULT 'protected' CONSTRAINT organisations_privacy_mode_check CHECK (privacy_mode IN ('protected','small'))")
    op.execute("ALTER TABLE organisations ADD COLUMN min_group SMALLINT NOT NULL DEFAULT 5 CONSTRAINT organisations_min_group_check CHECK (min_group >= 3)")
    op.execute("ALTER TABLE organisations ADD COLUMN small_mode_activated_at TIMESTAMPTZ")
    op.execute("ALTER TABLE organisations ADD COLUMN small_mode_activated_by UUID REFERENCES users(user_id) ON DELETE SET NULL")
    op.execute("ALTER TABLE organisations ADD COLUMN is_synthetic BOOLEAN NOT NULL DEFAULT false")
    op.execute("ALTER TABLE memberships ADD COLUMN connected_at TIMESTAMPTZ")
    op.execute("ALTER TABLE memberships ADD COLUMN counted_via_join_at TIMESTAMPTZ")
    op.execute("ALTER TABLE projects ADD COLUMN kind TEXT NOT NULL DEFAULT 'normal' CONSTRAINT projects_kind_check CHECK (kind IN ('normal','seat'))")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN kind")
    for col in ("counted_via_join_at", "connected_at"):
        op.execute(f"ALTER TABLE memberships DROP COLUMN {col}")
    for col in ("is_synthetic", "small_mode_activated_by", "small_mode_activated_at", "min_group", "privacy_mode"):
        op.execute(f"ALTER TABLE organisations DROP COLUMN {col}")
