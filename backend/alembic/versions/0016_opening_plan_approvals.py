"""Record immutable owner approval of exact opening import plans."""

import sqlalchemy as sa
from alembic import op

revision = "0016_opening_plan_approvals"
down_revision = "0015_opening_import_plans"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "opening_plan_approvals",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("plan_id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("plan_hash", sa.String(64), nullable=False),
        sa.Column("approved_at_us", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "plan_id"], ["opening_import_plans.shop_id", "opening_import_plans.id"]
        ),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER opening_plan_approval_no_{operation.lower()} BEFORE {operation} "
            "ON opening_plan_approvals BEGIN SELECT RAISE(ABORT, 'immutable import approval'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM opening_plan_approvals)")):
        raise RuntimeError("Downgrade would discard import approvals")
    op.drop_table("opening_plan_approvals")
