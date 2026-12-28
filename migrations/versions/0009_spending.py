"""Spend tracking: monthly totals per category from bank statements, and the investor's payee labels (ADR-0037).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-28

No statement row is stored. A month read again is a new version, never an overwrite; the newest one counts. All
three tables are append-only, in each dataset schema.
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

APP_ROLE = {"demo": "artha_demo", "real": "artha_real"}
TABLES = ["spend_totals", "spend_months", "spend_payees"]


def dataset_sql(s: str) -> list[str]:
    stmts = [
        f"""CREATE TABLE {s}.spend_months (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            account text NOT NULL CHECK (length(account) BETWEEN 1 AND 60),
            month date NOT NULL CHECK (extract(day FROM month) = 1),
            first_day date NOT NULL,
            last_day date NOT NULL,
            row_count integer NOT NULL CHECK (row_count > 0),
            whole boolean NOT NULL,
            money_in_inr numeric(20,2) NOT NULL CHECK (money_in_inr >= 0),
            money_out_inr numeric(20,2) NOT NULL CHECK (money_out_inr >= 0),
            recorded_at timestamptz NOT NULL DEFAULT now(),
            CHECK (first_day <= last_day),
            CHECK (date_trunc('month', first_day) = month AND date_trunc('month', last_day) = month)
        )""",
        f"CREATE INDEX spend_months_latest ON {s}.spend_months (account, month, id DESC)",
        f"""CREATE TABLE {s}.spend_totals (
            month_id bigint NOT NULL REFERENCES {s}.spend_months (id),
            category text NOT NULL,
            amount_inr numeric(20,2) NOT NULL CHECK (amount_inr > 0),
            PRIMARY KEY (month_id, category)
        )""",
        f"""CREATE TABLE {s}.spend_payees (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            payee text NOT NULL CHECK (length(payee) BETWEEN 1 AND 200),
            category text NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now()
        )""",
    ]
    for t in TABLES:
        stmts += [
            f"CREATE TRIGGER {t}_append_only BEFORE UPDATE OR DELETE ON {s}.{t} "
            "FOR EACH ROW EXECUTE FUNCTION ref.reject_mutation()",
            f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON {s}.{t} "
            "FOR EACH STATEMENT EXECUTE FUNCTION ref.reject_mutation()",
        ]
    stmts.append(f"GRANT SELECT, INSERT ON {', '.join(f'{s}.{t}' for t in TABLES)} TO {APP_ROLE[s]}")
    return stmts


def upgrade() -> None:
    for s in ("demo", "real"):
        for stmt in dataset_sql(s):
            op.execute(stmt)


def downgrade() -> None:
    for s in ("demo", "real"):
        for t in TABLES:
            op.execute(f"DROP TABLE {s}.{t}")
