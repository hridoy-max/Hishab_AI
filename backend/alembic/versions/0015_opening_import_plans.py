"""Persist server-hashed customer opening import previews."""

import sqlalchemy as sa
from alembic import op

revision = "0015_opening_import_plans"
down_revision = "0014_evidence_review"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "opening_import_plans",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("plan_hash", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "session_id"], ["migration_sessions.shop_id", "migration_sessions.id"]
        ),
    )
    op.create_index(
        "ix_opening_import_plans_session", "opening_import_plans", ["shop_id", "session_id"]
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER opening_import_plan_no_{operation.lower()} BEFORE {operation} "
            "ON opening_import_plans BEGIN SELECT RAISE(ABORT, 'immutable import plan'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM opening_import_plans)")):
        raise RuntimeError("Downgrade would discard import previews")
    op.drop_table("opening_import_plans")
