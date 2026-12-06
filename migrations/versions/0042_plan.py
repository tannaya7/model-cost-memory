"""Plan: free or pro, per project.

Revision ID: 0042
Revises: 0041

Existing projects are grandfathered as pro, so nobody loses anything on upgrade. New projects get 'free'
from the create path in code, not from the column default.
"""

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE projects ADD COLUMN plan TEXT NOT NULL DEFAULT 'pro'
            CONSTRAINT projects_plan_check CHECK (plan IN ('free','pro'))""")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN plan")
