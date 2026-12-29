"""Money in per kind, and the investor's payer labels (ADR-0047).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-29

What a month's kinds do not add up to is money in that nobody has sorted, so an older month simply has none.
Append-only, like the other spend tables.
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

APP_ROLE = {"demo": "artha_demo", "real": "artha_real"}
TABLES = {
    "spend_income": """(
        month_id bigint NOT NULL REFERENCES {s}.spend_months (id),
        kind text NOT NULL,
        amount_inr numeric(20,2) NOT NULL CHECK (amount_inr > 0),
        PRIMARY KEY (month_id, kind)
    )""",
    "spend_payers": """(
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        payer text NOT NULL CHECK (length(payer) BETWEEN 1 AND 200),
        kind text NOT NULL,
        recorded_at timestamptz NOT NULL DEFAULT now()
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
