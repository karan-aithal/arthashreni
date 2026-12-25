"""Approval workflow (Phase 9): the amount of a MODIFY decision, and one final decision per line.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-21

APPROVE and MODIFY are final: they can book money in the reserve ledger, so a second one on the same line is a
database error, not only a code check (ADR-0032).
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for s in ("demo", "real"):
        op.execute(
            f"ALTER TABLE {s}.decisions ADD COLUMN modified_amount_inr numeric(20,2), "
            "ADD CONSTRAINT decisions_amount_only_on_modify CHECK "
            "(modified_amount_inr IS NULL OR (decision = 'MODIFY' AND modified_amount_inr >= 0))"
        )
        op.execute(
            f"CREATE UNIQUE INDEX decisions_one_final ON {s}.decisions (line_id) "
            "WHERE decision IN ('APPROVE', 'MODIFY')"
        )


def downgrade() -> None:
    for s in ("demo", "real"):
        op.execute(f"DROP INDEX {s}.decisions_one_final")
        op.execute(f"ALTER TABLE {s}.decisions DROP COLUMN modified_amount_inr")
