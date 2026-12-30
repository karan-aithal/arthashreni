"""Recognise a file's format from its extension and header names (D4)."""

from pathlib import Path

from arthashreni.ingestion.bank import StatementError
from arthashreni.ingestion.post_office import read_rd
from arthashreni.ingestion.tables import peek_headers

CAS_PDF = "CAS_PDF"
TRANSACTIONS = "CSV_TEMPLATE"
CORPORATE_ACTIONS = "CSV_CORPORATE_ACTIONS"
HOLDINGS = "CSV_HOLDINGS"
ZERODHA_TRADEBOOK = "ZERODHA_TRADEBOOK"
ZERODHA_HOLDINGS = "ZERODHA_HOLDINGS"
INDMONEY = "INDMONEY"
INDMONEY_TRADES = "INDMONEY_TRADES"
INDMONEY_HOLDINGS = "INDMONEY_HOLDINGS"
INDMONEY_TAX = "INDMONEY_TAX"
INDMONEY_DIVIDENDS = "INDMONEY_DIVIDENDS"
INDMONEY_DEPOSITS = "INDMONEY_DEPOSITS"
INDMONEY_REPORTS = (INDMONEY_TRADES, INDMONEY_HOLDINGS, INDMONEY_TAX, INDMONEY_DIVIDENDS, INDMONEY_DEPOSITS)
PO_RD = "PO_RD"

# Needs an account chosen by the investor because the file itself does not name one.
NEEDS_ACCOUNT = {ZERODHA_TRADEBOOK, ZERODHA_HOLDINGS, INDMONEY}

_SIGNATURES: list[tuple[str, set[str]]] = [
    (ZERODHA_TRADEBOOK, {"trade_type", "trade_id", "isin"}),
    (INDMONEY, {"usd_inr_rate", "amount_usd", "txn_type"}),
    (INDMONEY_TRADES, {"trade_date", "ticker", "side", "amount", "commission", "status"}),
    (INDMONEY_HOLDINGS, {"symbol", "as_of_date", "cost_price", "invested_value"}),
    (INDMONEY_TAX, {"us_stocks_summary", "financial_year", "client_pan"}),
    (INDMONEY_DIVIDENDS, {"symbol", "date_of_credit", "gross_dividend", "tax_withheld", "net_dividend"}),
    (INDMONEY_DEPOSITS, {"money_movement", "inr_amount", "gst_charged", "exchange_rate", "usd_amount"}),
    (CORPORATE_ACTIONS, {"action_type", "ex_date", "ratio_from", "ratio_to"}),
    (TRANSACTIONS, {"asset_ref", "txn_type", "trade_date"}),
    (HOLDINGS, {"asset_ref", "as_of", "units"}),
    (ZERODHA_HOLDINGS, {"isin", "quantity_available", "average_price"}),
]


def detect_format(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return CAS_PDF
    if suffix == ".xls":
        try:
            return PO_RD if read_rd(path) else None
        except StatementError:
            return None
    if suffix not in {".csv", ".xlsx"}:
        return None
    headers = peek_headers(path)
    for kind, required in _SIGNATURES:
        if required <= headers:
            return kind
    return None
