"""Recurring deposits as an asset class, and the post office's RD history as an import source (ADR-0042).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-29

An RD has no ISIN, AMFI code or exchange, so its reference sits in `ticker` without an exchange. The downgrade
fails while an RD is stored, because ledger rows are never deleted.
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

CLASSES = "EQUITY_IN EQUITY_US MF ETF_IN ETF_US GOLD_ETF SILVER_ETF SGB DIGITAL_GOLD CASH".split()
KINDS = (
    "CAS_CAMS CAS_KFIN CAS_NSDL CAS_CDSL ZERODHA_CONSOLE INDMONEY CSV_TEMPLATE "
    "CSV_CORPORATE_ACTIONS CSV_HOLDINGS MANUAL"
).split()


def _check(table: str, name: str, rule: str) -> None:
    op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}, ADD CONSTRAINT {name} CHECK ({rule})")


def _lists(classes: list[str], kinds: list[str]) -> None:
    def q(items: list[str]) -> str:
        return ", ".join(f"'{i}'" for i in items)

    _check("ref.assets", "assets_asset_class_check", f"asset_class IN ({q(classes)})")
    for s in ("demo", "real"):
        _check(f"{s}.import_batches", "import_batches_source_kind_check", f"source_kind IN ({q(kinds)})")


def upgrade() -> None:
    _lists([*CLASSES, "RD"], [*KINDS, "PO_RD"])
    _check(
        "ref.assets", "ticker_needs_mic", "ticker IS NULL OR exchange_mic IS NOT NULL OR asset_class = 'RD'"
    )
    op.execute("CREATE UNIQUE INDEX assets_rd_ref ON ref.assets (ticker, is_demo) WHERE asset_class = 'RD'")


def downgrade() -> None:
    op.execute("DROP INDEX ref.assets_rd_ref")
    _check("ref.assets", "ticker_needs_mic", "ticker IS NULL OR exchange_mic IS NOT NULL")
    _lists(CLASSES, KINDS)
