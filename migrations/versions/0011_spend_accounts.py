"""Names of the banks and cards in spend tracking (ADR-0044).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-29

Append-only: a new name is a new row, and the newest one counts. `key` is what spend_months.account holds.
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

APP_ROLE = {"demo": "artha_demo", "real": "artha_real"}


def upgrade() -> None:
    for s, role in APP_ROLE.items():
        t = f"{s}.spend_accounts"
        op.execute(
            f"""CREATE TABLE {t} (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                key text NOT NULL CHECK (length(key) BETWEEN 1 AND 60),
                name text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
                kind text NOT NULL CHECK (kind IN ('BANK', 'CARD')),
                recorded_at timestamptz NOT NULL DEFAULT now()
            )"""
        )
        op.execute(
            f"CREATE TRIGGER spend_accounts_append_only BEFORE UPDATE OR DELETE ON {t} "
            "FOR EACH ROW EXECUTE FUNCTION ref.reject_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER spend_accounts_no_truncate BEFORE TRUNCATE ON {t} "
            "FOR EACH STATEMENT EXECUTE FUNCTION ref.reject_mutation()"
        )
        op.execute(f"GRANT SELECT, INSERT ON {t} TO {role}")


def downgrade() -> None:
    for s in APP_ROLE:
        op.execute(f"DROP TABLE {s}.spend_accounts")
