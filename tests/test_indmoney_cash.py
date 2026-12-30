"""INDmoney's Dividend and Deposit and Withdrawal Reports (ADR-0053). Every figure is invented."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arthashreni.analytics.valuation import income_and_costs
from arthashreni.db.session import session_scope
from arthashreni.ingestion import detect, indmoney
from arthashreni.ingestion.common import ParsedFile
from arthashreni.ledger.models import NewTxn
from arthashreni.ledger.repository import load_effective
from arthashreni.matching import load
from arthashreni.spending import Month, Paid, Stored
from tests.helpers import D, FakeResolver
from tests.test_import_api import client  # noqa: F401
from tests.test_indmoney_reports import trades
from tests.test_indmoney_upload import Flow, book, buy, holdings, rates, tax  # noqa: F401

pytestmark = pytest.mark.usefixtures("ledger_db")

NOTE = ["Disclaimer:-"], ["* The balance may contain a mismatch of upto $0.1."]


def dividends(path: Path, *rows: tuple[str, str, str, float, float, float]) -> Path:
    top = [["Dividends Report"], ["Period From", "2026-04-01"], ["Period To", "2027-03-31"],
           ["Account Number", "000000000"], []]  # fmt: skip
    head = ["Symbol", "Name", "Date of Credit", "($) Gross Dividend", "($) Tax Withheld", "($) Net Dividend"]
    return book(path, [*top, head, *map(list, rows), [], *map(list, NOTE)])


def deposit(
    day: str, inr: float, gst: object, rate: float, usd: float, tcs: object = "-", kind: str = "Deposit"
) -> list[object]:
    return [day, "DEMO BANK", kind, inr, gst, tcs, "-", rate, usd, "X"]


def deposits(path: Path, *rows: list[object], inr: float, gst: float, usd: float) -> Path:
    top = [["Name", "Demo Person"], ["Financial Year", "2026-27"], ["Total funds converted(INR)", inr],
           ["a. Total funds converted(INR) for Deposit", inr], ["Total GST paid(INR)", gst],
           ["Total funds(USD)", usd], []]  # fmt: skip
    head = ["Transaction Date", "Bank Used", "Money Movement", "INR Amount", "GST Charged",
            "TCS Charged(Indicative)", "Bank Fixed Fee", "Exchange Rate", "USD Amount", "Broker"]  # fmt: skip
    return book(path, [*top, head, *rows, [], *map(list, NOTE)])


def read(path: Path) -> ParsedFile:
    assert detect.detect_format(path) == detect.INDMONEY_DEPOSITS
    res = FakeResolver()
    res.add_account("US")
    return indmoney.parse_deposits(path, res, "US")


def test_a_deposit_is_the_rupees_the_gst_and_the_dollars(tmp_path: Path) -> None:
    one = deposit("2026-11-04", 2045, 45, 80, 25)
    out = read(deposits(tmp_path / "d.xlsx", one, inr=2045, gst=45, usd=25))
    assert out.blocking == [] and (out.period_start, out.period_end) == (date(2026, 11, 4),) * 2
    got = [r.candidate for r in out.rows]
    assert all(isinstance(c, NewTxn) for c in got)
    assert [(c.type, c.currency, c.net_cash_orig, c.net_cash_inr, c.fx_rate_type) for c in got] == [  # type: ignore[union-attr]
        ("DEPOSIT", "INR", D(2045), D(2045), None),
        ("TAX", "INR", D(-45), D(-45), None),
        ("FX_CONVERSION", "USD", D(25), D(2000), "BROKER_ACTUAL"),
    ]
    assert "Demo Person" not in str(out)


@pytest.mark.parametrize(
    ("row", "status", "why"),
    [
        (deposit("2026-11-04", 2045, 45, 80, 26), "REJECTED", "not $26"),
        (deposit("2026-11-04", 2045, 45, 80, 25, tcs=10), "AMBIGUOUS", "TCS"),
        (deposit("2026-11-04", 2045, 45, 80, 25, kind="Withdrawal"), "AMBIGUOUS", "only deposits"),
        (deposit("2026-11-04", 45, 45, 80, 25), "REJECTED", "GST below"),
    ],
)
def test_a_deposit_that_is_not_understood_is_not_added(
    tmp_path: Path, row: list[object], status: str, why: str
) -> None:
    out = read(deposits(tmp_path / "d.xlsx", row, inr=2045, gst=45, usd=25))
    assert [(r.status, r.candidate) for r in out.rows] == [(status, None)] and why in str(out.rows[0].reason)


def test_a_deposit_report_must_add_up_to_its_totals(tmp_path: Path) -> None:
    one = deposit("2026-11-04", 2000, "-", 80, 25)
    out = read(deposits(tmp_path / "d.xlsx", one, inr=4000, gst=0, usd=25))
    assert len(out.rows) == 2  # no GST, no tax row
    assert out.blocking == ["the report states total_funds_converted_inr 4000, its rows give 2000"]


def test_dividends_and_deposits_reach_the_ledger_once(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    rates: list[str],  # noqa: F811
) -> None:
    f = Flow(client)
    f.commit(f.preview(trades(tmp_path / "t.xlsx", buy("2026-06-01", "PAY", 1, 50), buys=50)))
    rows = [
        ("PAY", "Pay Corp", "2026-05-20", 0.10, 0.02, 0.08),
        ("PAY", "Pay Corp", "2026-08-20", 0.10, 0.02, 0.08),
        ("NEVR", "Never Bought ETF", "2026-08-20", 0.01, 0, 0.01),
    ]
    d = f.preview(dividends(tmp_path / "d.xlsx", *rows))
    assert [r["type"] for r in d["rows"]] == ["DIVIDEND"] * 3 and d["can_commit"]
    assert D(d["rows"][0]["net_cash_inr"]["value"]) == D("6.4")  # 0.08 at 80
    assert any("Paid before the first purchase in the ledger: NEVR, PAY." in w for w in d["warnings"])
    assert f.commit(d) == {"inserted": 3, "open_differences": 0}

    d = f.preview(dividends(tmp_path / "d2.xlsx", *rows, ("PAY", "Pay", "2026-11-20", 0.10, 0.05, 0.01)))
    assert [r["status"] for r in d["rows"]] == ["DUPLICATE"] * 3 + ["REJECTED"]
    assert "is not the net 0.01" in d["rows"][3]["reason"]
    f.reject(d)

    two = [deposit("2026-05-29", 1045, 45, 80, 12.5), deposit("2026-05-29", 1045, 45, 80, 12.5)]
    d = f.preview(deposits(tmp_path / "c.xlsx", *two, inr=2090, gst=90, usd=25))
    assert f.commit(d) == {"inserted": 6, "open_differences": 0}  # two equal deposits of one day are two
    third = deposit("2026-11-04", 1045, 45, 80, 12.5)
    d = f.preview(deposits(tmp_path / "c2.xlsx", third, *two, inr=3135, gst=135, usd=37.5))
    assert sorted(r["status"] for r in d["rows"]) == ["DUPLICATE"] * 6 + ["NEW"] * 3
    f.commit(d)

    with session_scope("demo") as db:
        got = income_and_costs(load_effective(db), date(2026, 12, 30))
        assert (got.dividends_inr.value, got.taxes_inr.value) == (
            D("13.6"),
            D("138.2"),
        )  # 3.2 US tax, 135 GST
        # the bank payment of 4 November is matched by the whole deposit, GST included
        paid = Paid(date(2026, 11, 4), "INDMONEY", D(1045))
        month = Month(date(2026, 11, 1), date(2026, 11, 1), date(2026, 11, 30), 1, True, D(0),
                      {"investment": D(1045)}, {}, (paid,))  # fmt: skip
        found = load(db, [Stored(1, "SBI", month)], date(2026, 12, 30))
        assert [(x.state, x.asset) for x in found.lines] == [("IN_LEDGER", "Platform balance")]
        assert found.problems == 0
        assert (
            db.execute(text("SELECT asset_class FROM ref.assets WHERE ticker = 'NEVR'")).scalar() == "ETF_US"
        )


def test_trades_of_earlier_years_can_follow_the_holdings(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    rates: list[str],  # noqa: F811
) -> None:
    f = Flow(client)
    f.commit(f.preview(trades(tmp_path / "now.xlsx", buy("2026-07-01", "LATE", 0.1, 50), buys=5)))
    d = f.preview(holdings(tmp_path / "h.xlsx", [("LATE", "Late Corp", 0.35, 14.0, 60)]))
    assert f.commit(d) == {"inserted": 1, "open_differences": 1}
    # the tax report could estimate the rest, and says that the real report is better
    d = f.preview(tax(tmp_path / "x.xlsx", [("Late Corporation", "2025-02-03", 720, 900, 0)]))
    assert d["can_commit"] and any("discard this preview" in w for w in d["warnings"])
    f.reject(d)
    old = buy("2025-02-03", "LATE", 0.25, 36)
    d = f.preview(trades(tmp_path / "old.xlsx", old, buys=9))
    assert f.commit(d) == {"inserted": 1, "open_differences": 0}
