"""add entry revisions and correction plans

Revision ID: 0006_entry_corrections
Revises: 0005_customer_ledger
Create Date: 2026-12-17 23:44:11.506317
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_entry_corrections"
down_revision: str | Sequence[str] | None = "0005_customer_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    change_receipt_constraint("IN (200, 201)")
    op.create_table(
        "correction_plans",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_hash", sa.String(length=64), nullable=False),
        sa.Column("request_body", sa.JSON(), nullable=False),
        sa.Column("impact", sa.JSON(), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "length(plan_hash) = 64 AND created_at_us >= 0", name="ck_correction_plan"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
    )
    op.create_table(
        "correction_groups",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("impact", sa.JSON(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND length(reason) BETWEEN 3 AND 200", name="ck_correction_group"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "plan_id"],
            ["correction_plans.shop_id", "correction_plans.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "plan_id"),
    )
    op.create_table(
        "entry_revisions",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("voided", sa.Boolean(create_constraint=True), nullable=False),
        sa.CheckConstraint(
            "version >= 2 AND typeof(amount_paisa) = 'integer' AND amount_paisa BETWEEN 0 AND 100000000 AND (NOT voided OR amount_paisa = 0)",
            name="ck_entry_revision",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "entry_id"],
            ["entries.shop_id", "entries.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "group_id"],
            ["correction_groups.shop_id", "correction_groups.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "entry_id", "version"),
    )
    with op.batch_alter_table("entries", schema=None) as batch_op:
        batch_op.drop_index(
            batch_op.f("uq_entries_cash_day"), sqlite_where=sa.text("kind = 'cash_sales'")
        )
        batch_op.create_index(
            "ix_entries_cash_day",
            ["shop_id", "business_date"],
            unique=False,
            sqlite_where=sa.text("kind = 'cash_sales'"),
        )

    op.execute("""
        CREATE TRIGGER entries_one_active_cash BEFORE INSERT ON entries
        WHEN NEW.kind = 'cash_sales' AND EXISTS (
            SELECT 1 FROM entries AS e
            WHERE e.shop_id = NEW.shop_id AND e.business_date = NEW.business_date
              AND e.kind = 'cash_sales' AND NOT EXISTS (
                  SELECT 1 FROM entry_revisions AS r
                  WHERE r.shop_id = e.shop_id AND r.entry_id = e.id AND r.voided = 1
              )
        )
        BEGIN SELECT RAISE(ABORT, 'cash sales already active'); END
    """)
    op.execute("""
        CREATE TRIGGER entry_revisions_validate BEFORE INSERT ON entry_revisions
        WHEN NEW.version <> COALESCE((
            SELECT MAX(version) FROM entry_revisions
            WHERE shop_id = NEW.shop_id AND entry_id = NEW.entry_id
        ), 1) + 1 OR EXISTS (
            SELECT 1 FROM entry_revisions
            WHERE shop_id = NEW.shop_id AND entry_id = NEW.entry_id AND voided = 1
        ) OR EXISTS (
            SELECT 1 FROM entries
            WHERE shop_id = NEW.shop_id AND id = NEW.entry_id
              AND ((kind = 'opening' AND NEW.voided = 1)
                OR (kind NOT IN ('opening', 'cash_sales') AND NEW.voided = 0 AND NEW.amount_paisa = 0))
        )
        BEGIN SELECT RAISE(ABORT, 'invalid entry revision'); END
    """)
    for table in ("entry_revisions", "correction_groups", "correction_plans"):
        create_append_only_triggers(table)


def create_append_only_triggers(table: str) -> None:
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
            "BEGIN SELECT RAISE(ABORT, 'append-only ledger'); END"
        )


def change_receipt_constraint(status_constraint: str) -> None:
    table = "ledger_write_receipts"
    for operation in ("update", "delete"):
        op.execute(f"DROP TRIGGER {table}_no_{operation}")
    with op.batch_alter_table(table) as batch_op:
        batch_op.drop_constraint("ck_ledger_receipt", type_="check")
        batch_op.create_check_constraint(
            "ck_ledger_receipt", f"length(fingerprint) = 64 AND status_code {status_constraint}"
        )
    create_append_only_triggers(table)


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM correction_groups UNION ALL SELECT 1 FROM correction_plans)"
        )
    ):
        raise RuntimeError("Downgrade would discard correction history")
    op.execute("DROP TRIGGER entries_one_active_cash")
    op.execute("DROP TRIGGER entry_revisions_validate")
    with op.batch_alter_table("entries", schema=None) as batch_op:
        batch_op.drop_index("ix_entries_cash_day", sqlite_where=sa.text("kind = 'cash_sales'"))
        batch_op.create_index(
            batch_op.f("uq_entries_cash_day"),
            ["shop_id", "business_date"],
            unique=1,
            sqlite_where=sa.text("kind = 'cash_sales'"),
        )

    op.drop_table("entry_revisions")
    op.drop_table("correction_groups")
    op.drop_table("correction_plans")
    change_receipt_constraint("= 201")
