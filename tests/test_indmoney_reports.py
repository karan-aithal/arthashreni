"""The real INDmoney Trades and Holdings Reports (ADR-0050). Layout as exported; every figure is invented."""

from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

from arthashreni.ingestion import detect, indmoney
from arthashreni.ingestion.common import ParsedFile
from arthashreni.ledger.models import NewStatementHolding, NewTxn
from arthashreni.ledger.types import TxnType
from tests.helpers import D, FakeResolver

HEAD = [
    "Trade Date",
    "Ticker",
    "Side",
    "Quantity",
    "($) Price",
    "($) Amount",
    "($) Commission",
    "Status",
    "Broker",
]
END = "INDMONEY GLOBAL"
BUY = ["2026-05-07", "UST", "Buy", 0.012345679, 250, 3.08641975, 0.01, "FILLED", END]
SELL = ["2026-06-01", "UST", "Sell", 0.01, 220, 2.2, 0.02, "FILLED", END]
NOTE = ["* The report may not reflect the entire scope of your investment portfolio."]


@pytest.fixture
def res() -> FakeResolver:
    r = FakeResolver()
    r.add_account("US")
    r.add_asset("TICKER:UST", "EQUITY_US", "USD")
    return r


def trades(
    path: Path,
    *rows: list[object],
    count: int | None = None,
    buys: float = 3.09,
    sells: float = 0,
    fees: float = 0.01,
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Total Trades", len(rows) if count is None else count])
    ws.append(["Total Buy Amount ($)", buys])
    ws.append(["Total Sell Amount ($)", sells])
    ws.append(["Total Commission ($)", fees])
    for row in ([], [], HEAD, *rows, [], ["Disclaimer:-"], NOTE):
        ws.append(row)
    wb.save(path)
    return path


def holdings(
    path: Path, units: float, day: str = "2026-12-29", price: float | None = 260, value: float | None = None
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Holdings Details"])
    ws.append(["As Of Date", day])
    ws.append(["Account Number", "000000000"])
    ws.append([])
    ws.append(
        [
            "Symbol",
            "Name",
            "Quantity",
            "($) Cost Price",
            "($) Invested Value",
            "($) Market Price",
            "($) Market Value",
        ]
    )
    if value is None and price is not None:
        value = round(units * price, 4)
    ws.append(["UST", "Us Test", units, 250, 3.09, price, value])
    ws.append(["Disclaimer:-"])
    ws.append(NOTE)
    wb.save(path)
    return path


def read(path: Path, res: FakeResolver) -> ParsedFile:
    return indmoney.parse_trades(path, res, "US")


def test_a_trades_report_is_recognised_and_read(tmp_path: Path, res: FakeResolver) -> None:
    p = trades(tmp_path / "t.xlsx", BUY, SELL, sells=2.2, fees=0.03)
    assert detect.detect_format(p) == detect.INDMONEY_TRADES
    out = read(p, res)
    assert out.blocking == [] and [r.status for r in out.rows] == ["NEW", "NEW"]  # the disclaimer is no row
    buy, sell = (r.candidate for r in out.rows)
    assert isinstance(buy, NewTxn) and isinstance(sell, NewTxn)
    assert (buy.type, buy.quantity, buy.price) == (TxnType.BUY, D("0.01234568"), D(250))
    assert buy.net_cash_orig == D("-3.0964") and buy.fees == D("0.01")
    assert (buy.fx_rate, buy.fx_rate_type) == (D(90), "FBIL_REF")  # never called the broker's own rate
    assert sell.type is TxnType.SELL and sell.net_cash_orig == D("2.1800")
    assert (out.period_start, out.period_end) == (date(2026, 5, 7), date(2026, 6, 1))


@pytest.mark.parametrize(
    ("change", "label"),
    [
        ({"count": 3}, "total_trades"),
        ({"buys": 9.99}, "total_buy"),
        ({"sells": 1}, "total_sell"),
        ({"fees": 1}, "total_comm"),
    ],
)
def test_rows_that_miss_the_printed_totals_block_the_file(
    tmp_path: Path, res: FakeResolver, change: dict[str, float], label: str
) -> None:
    problems = read(trades(tmp_path / "t.xlsx", BUY, **change), res).blocking  # type: ignore[arg-type]
    assert len(problems) == 1 and label in problems[0]


def test_rows_that_cannot_be_trusted_are_held_back(tmp_path: Path, res: FakeResolver) -> None:
    def changed(col: int, value: object) -> list[object]:
        return [*BUY[:col], value, *BUY[col + 1 :]]

    p = trades(
        tmp_path / "t.xlsx", changed(7, "CANCELLED"), changed(2, "Short"), changed(3, 0.5), changed(1, "NEW")
    )
    rows = read(p, res).rows
    assert [r.status for r in rows] == ["AMBIGUOUS", "REJECTED", "REJECTED", "REJECTED"]
    for row, why in zip(rows, ("CANCELLED", "unknown side", "quantity x price", "TICKER:NEW"), strict=True):
        assert why in (row.reason or "")


def test_a_holdings_report_names_its_own_date(tmp_path: Path, res: FakeResolver) -> None:
    p = holdings(tmp_path / "h.xlsx", 0.012345679)
    assert detect.detect_format(p) == detect.INDMONEY_HOLDINGS
    out = indmoney.parse_holdings(p, res, "US")
    assert len(out.rows) == 1
    h = out.rows[0].candidate
    assert isinstance(h, NewStatementHolding)
    assert (h.as_of, h.units, h.price) == (date(2026, 12, 29), D("0.01234568"), D(260))
    assert "saves its market prices for 2026-12-29" in out.warnings[0]


def test_a_holding_whose_price_cannot_be_trusted(tmp_path: Path, res: FakeResolver) -> None:
    wrong = indmoney.parse_holdings(holdings(tmp_path / "w.xlsx", 2, value=99), res, "US").rows[0]
    assert wrong.status == "REJECTED" and "quantity x price = 520.0000" in (wrong.reason or "")
    assert (
        indmoney.parse_holdings(holdings(tmp_path / "z.xlsx", 2, price=0), res, "US").rows[0].candidate
        is None
    )
    out = indmoney.parse_holdings(holdings(tmp_path / "n.xlsx", 2, price=None), res, "US")
    h = out.rows[0].candidate  # the units still count
    assert isinstance(h, NewStatementHolding) and h.price is None and out.warnings == []
