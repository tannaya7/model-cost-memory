"""A new alert kind: one call used far more tokens than a usual call of its AI task.

Revision ID: 0049
Revises: 0048
"""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

OLD = "'VERSION_REGRESSION','SILENT_DROP','MODEL_DEPRECATED','TOKEN_BURST','BUDGET','TRIAL_BUDGET','MODEL_RETIRING','MODEL_NOTICE','LIMIT_RISK'"
NEW = "'VERSION_REGRESSION','SILENT_DROP','MODEL_DEPRECATED','TOKEN_BURST','BUDGET','TRIAL_BUDGET','MODEL_RETIRING','MODEL_NOTICE','LIMIT_RISK','CALL_OUTLIER'"


def upgrade() -> None:
    op.execute("ALTER TABLE alerts DROP CONSTRAINT alerts_kind_check")
    op.execute(f"ALTER TABLE alerts ADD CONSTRAINT alerts_kind_check CHECK (kind IN ({NEW}))")


def downgrade() -> None:
    op.execute("DELETE FROM alerts WHERE kind = 'CALL_OUTLIER'")
    op.execute("ALTER TABLE alerts DROP CONSTRAINT alerts_kind_check")
    op.execute(f"ALTER TABLE alerts ADD CONSTRAINT alerts_kind_check CHECK (kind IN ({OLD}))")
