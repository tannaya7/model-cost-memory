"""The monthly plan fee a project pays, for sharing across its AI tasks.

Revision ID: 0041
Revises: 0040

projects.plan_fee_usd_month   what the owner says they pay each month for a subscription plan (NULL = not entered).
                              An input to an estimate, never a metered figure.
"""

from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE projects ADD COLUMN plan_fee_usd_month NUMERIC(10,2)
            CONSTRAINT projects_plan_fee_check CHECK (plan_fee_usd_month >= 0 AND plan_fee_usd_month <= 100000)""")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN plan_fee_usd_month")
