"""US stocks known only by the ticker an INDmoney report gives, and its tax report as a source (ADR-0052).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-30

The reports do not name an exchange, so a dollar asset may have none. Its name and kind arrive with a later
report, but
the app cannot change stored assets. One function fills the two in, only where the ticker still stands for the
name. The downgrade fails while such rows are stored.
"""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

KINDS = (
    "CAS_CAMS CAS_KFIN CAS_NSDL CAS_CDSL ZERODHA_CONSOLE INDMONEY CSV_TEMPLATE "
    "CSV_CORPORATE_ACTIONS CSV_HOLDINGS MANUAL PO_RD"
).split()
RULE = "ticker IS NULL OR exchange_mic IS NOT NULL OR asset_class = 'RD'"


def _check(table: str, name: str, rule: str) -> None:
    op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}, ADD CONSTRAINT {name} CHECK ({rule})")


def _kinds(kinds: list[str]) -> None:
    listed = ", ".join(f"'{k}'" for k in kinds)
    for s in ("demo", "real"):
        _check(f"{s}.import_batches", "import_batches_source_kind_check", f"source_kind IN ({listed})")


def upgrade() -> None:
    _kinds([*KINDS, "INDMONEY_TAX"])
    _check("ref.assets", "ticker_needs_mic", f"{RULE} OR currency = 'USD'")
    op.execute(
        "CREATE UNIQUE INDEX assets_us_ticker ON ref.assets (ticker, is_demo) "
        "WHERE exchange_mic IS NULL AND currency = 'USD'"
    )
    op.execute(
        """CREATE FUNCTION ref.name_us_asset(p_id bigint, p_name text, p_class text) RETURNS void
           LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
               UPDATE ref.assets SET name = p_name, asset_class = p_class
               WHERE id = p_id AND name = ticker AND exchange_mic IS NULL AND currency = 'USD'
                 AND p_class IN ('EQUITY_US', 'ETF_US') $$"""
    )
    op.execute("REVOKE ALL ON FUNCTION ref.name_us_asset(bigint, text, text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION ref.name_us_asset(bigint, text, text) TO artha_demo, artha_real")


def downgrade() -> None:
    op.execute("DROP FUNCTION ref.name_us_asset(bigint, text, text)")
    op.execute("DROP INDEX ref.assets_us_ticker")
    _check("ref.assets", "ticker_needs_mic", RULE)
    _kinds(KINDS)
