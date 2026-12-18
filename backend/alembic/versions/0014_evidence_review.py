"""Store owner corrections and eligibility decisions as append-only revisions."""

import sqlalchemy as sa
from alembic import op

revision = "0014_evidence_review"
down_revision = "0013_durable_extraction"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "evidence_review_revisions",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), primary_key=True),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("candidate", sa.JSON(), nullable=True),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "task_id", "ordinal"],
            [
                "extracted_evidence.shop_id",
                "extracted_evidence.task_id",
                "extracted_evidence.ordinal",
            ],
        ),
        sa.CheckConstraint(
            "version >= 2 AND status IN ('unreviewed', 'eligible', 'archived')",
            name="ck_evidence_review_revision",
        ),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER evidence_review_no_{operation.lower()} BEFORE {operation} "
            "ON evidence_review_revisions BEGIN SELECT RAISE(ABORT, 'immutable evidence review'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM evidence_review_revisions)")):
        raise RuntimeError("Downgrade would discard evidence review history")
    op.drop_table("evidence_review_revisions")
