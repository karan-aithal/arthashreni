"""The day, platform and amount of each payment for an investment (ADR-0048).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-29

Only these payments are kept one by one, so that they can be matched to the ledger. They hang on the version of
the month they were read with. Append-only, like the other spend tables.
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

APP_ROLE = {"demo": "artha_demo", "real": "artha_real"}
TABLES = {
    "spend_investments": """(
        month_id bigint NOT NULL REFERENCES {s}.spend_months (id),
        seq int NOT NULL,
        paid_on date NOT NULL,
        platform text CHECK (platform IN ('ZERODHA', 'INDMONEY')),
        amount_inr numeric(20,2) NOT NULL CHECK (amount_inr > 0),
        PRIMARY KEY (month_id, seq)
    )""",
}


def upgrade() -> None:
    for s, role in APP_ROLE.items():
        for t, columns in TABLES.items():
            op.execute(f"CREATE TABLE {s}.{t} {columns.format(s=s)}")
            op.execute(
                f"CREATE TRIGGER {t}_append_only BEFORE UPDATE OR DELETE ON {s}.{t} "
                "FOR EACH ROW EXECUTE FUNCTION ref.reject_mutation()"
            )
            op.execute(
                f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON {s}.{t} "
                "FOR EACH STATEMENT EXECUTE FUNCTION ref.reject_mutation()"
            )
            op.execute(f"GRANT SELECT, INSERT ON {s}.{t} TO {role}")


def downgrade() -> None:
    for s in APP_ROLE:
        for t in TABLES:
            op.execute(f"DROP TABLE {s}.{t}")
