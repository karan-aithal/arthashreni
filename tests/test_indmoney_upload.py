"""US stocks from INDmoney's three reports alone (ADR-0050, ADR-0051, ADR-0052). Every figure is invented."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import text

from arthashreni.api import imports
from arthashreni.core.config import get_settings
from arthashreni.db.as_of import price_as_of
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus
from arthashreni.ingestion.indmoney_gaps import _Open, find_split
from arthashreni.ingestion.sources.ingest import backfill_fx
from arthashreni.ingestion.sources.runner import RunResult, store_statement_price
from arthashreni.ledger.assets import resolve_asset
from tests.helpers import D
from tests.test_import_api import client  # noqa: F401
from tests.test_indmoney_reports import trades

pytestmark = pytest.mark.usefixtures("ledger_db")


def buy(day: str, ticker: str, units: float, price: float) -> list[object]:
    return [day, ticker, "Buy", units, price, units * price, 0.01, "FILLED", "X"]


# SPL split 1:3 between its two purchases; OLD, PART and GONE have earlier purchases that the report lacks
BOUGHT = [
    buy("2026-05-07", "SPL", 0.1, 90),
    buy("2026-11-02", "SPL", 0.07, 30),
    buy("2026-05-07", "OLD", 0.1, 50),
    buy("2026-06-01", "PART", 0.2, 10),
]
HOLD = [  # ticker, name, units, invested, market price
    ("SPL", "Split Japan Fund", 0.37, 11.1, 32),
    ("OLD", "Old Corp", 0.4, 14.0, 60),
    ("PART", "Part", 0.5, 7.0, 11),
    ("GONE", "Gone", 0.1, 5.0, 51),
]
# at 80 rupees to the dollar: OLD 720 INR = $9.00, all of it; PART 160 INR = $2.00 of the $5.00 missing
TAX = [
    ("Old Corporation", "2024-07-02", 240, 300, 0),
    ("OLD CORPORATION", "2025-04-01", 480, 600, 0),
    ("Old Corporation", "2026-05-07", 400, 500, 0),  # already in the ledger from the Trades Report
    ("Part Inc.", "2024-07-02", 160, 200, 0),
    ("Unrelated Inc.", "2024-07-02", 100, 100, 0),
]


def book(
    path: Path, rows: list[list[object]], sheet: str = "Sheet", first: list[list[object]] | None = None
) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    if first is not None:
        for r in first:
            ws.append(r)
        ws = wb.create_sheet(sheet)
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


def holdings(path: Path, rows: list[tuple[str, str, float, float, float]], day: str = "2026-12-29") -> Path:
    head = [
        "Symbol",
        "Name",
        "Quantity",
        "($) Cost Price",
        "($) Invested Value",
        "($) Market Price",
        "($) Market Value",
    ]
    body = [[t, n, u, i / u, i, p, round(u * p, 4)] for t, n, u, i, p in rows]
    return book(path, [["Holdings Details"], ["As Of Date", day], [], head, *body, ["Disclaimer:-"]])


def tax(path: Path, rows: list[tuple[str, str, int, int, int]] = TAX) -> Path:
    head = [
        "Country Name", "Name of the entity", "Date of acquiring interest", "Initial value of investment",
        "Closing Balance", "Total gross proceeds from sale or redemption of investment during the period",
    ]  # fmt: skip
    first = [["Client PAN:", "X"], ["Financial Year:", "2025-26"], ["US Stocks Summary"]]
    body = [["US", n, d, str(a), str(b), str(c)] for n, d, a, b, c in rows]
    return book(path, [["Schedule FA"], head, *body, [], ["1. A note"]], "Schedule FA", first)


def asset(ticker: str) -> Any:
    with session_scope("demo") as db:
        return resolve_asset(db, "demo", f"TICKER:{ticker}")


def price(ticker: str, day: date, known_at: datetime | None = None) -> Measured[Decimal]:
    with session_scope("demo") as db:
        return price_as_of(db, asset(ticker).id, day, known_at)


def send(c: TestClient, path: Path, **params: str) -> Any:
    return c.post("/imports/preview", params={"name": path.name, **params}, content=path.read_bytes())


class Flow:
    def __init__(self, c: TestClient) -> None:
        self.c = c

    def preview(self, path: Path, **params: str) -> dict[str, Any]:
        r = send(self.c, path, only="indmoney", **params)
        assert r.status_code == 201, r.text
        return self.c.get(f"/imports/{r.json()['batch_id']}").json()  # type: ignore[no-any-return]

    def commit(self, d: dict[str, Any]) -> dict[str, int]:
        r = self.c.post(f"/imports/{d['id']}/commit")
        assert r.status_code == 200, r.text
        out: dict[str, Any] = r.json()
        assert len(out.pop("differing")) == out["open_differences"]
        return out

    def reject(self, d: dict[str, Any]) -> None:
        assert self.c.post(f"/imports/{d['id']}/reject").status_code == 200


@pytest.fixture
def rates(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The rate source, answering 80 for every weekday asked. Gives the start days it was asked for."""
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["from"])
        days = [
            date.fromordinal(n) for n in range(date(2024, 6, 1).toordinal(), date(2026, 12, 30).toordinal())
        ]
        rows = [
            {"date": d.isoformat(), "base": "USD", "quote": "INR", "rate": 80}
            for d in days
            if d.weekday() < 5 and d.isoformat() >= asked[-1]
        ]
        return httpx.Response(200, json=rows)

    def fetch(dataset: Any, today: date, since: date) -> list[RunResult]:
        return backfill_fx(dataset, today, since, transport=httpx.MockTransport(answer))

    monkeypatch.setenv("ARTHA_CONSENTED_SOURCES", "fbil_ref")
    monkeypatch.setattr(imports, "backfill_fx", fetch)
    get_settings.cache_clear()
    yield asked
    monkeypatch.undo()
    get_settings.cache_clear()


def test_the_three_reports_are_enough(client: TestClient, tmp_path: Path, rates: list[str]) -> None:  # noqa: F811
    f = Flow(client)
    d = f.preview(holdings(tmp_path / "early.xlsx", HOLD))
    assert "add the Trades Report first" in d["blocking"][0] and not d["can_commit"]
    f.reject(d)
    d = f.preview(tax(tmp_path / "early-tax.xlsx"))
    assert "add the Trades Report and the Holdings Report first" in d["blocking"][0]
    f.reject(d)

    # the trades: stocks and rates set themselves up, in INDmoney's account whatever else is chosen
    t = trades(tmp_path / "t.xlsx", *BOUGHT, buys=18.1, fees=0.04)
    d = f.preview(t, account="COIN")
    assert d["can_commit"] and {r["status"] for r in d["rows"]} == {"NEW"}
    # the early tax report asked first, from five days before its oldest purchase; nothing was missing after that
    assert rates == ["2024-06-27"]
    assert f.commit(d) == {"inserted": 4, "open_differences": 0}
    assert (asset("SPL").exchange_mic, asset("SPL").currency) == (None, "USD")

    # the holdings: names, kinds, prices and the split
    d = f.preview(holdings(tmp_path / "h.xlsx", HOLD))
    split = [r for r in d["rows"] if r["type"] == "SPLIT"]
    assert len(split) == 1 and split[0]["asset"] == "Split Japan Fund"
    assert split[0]["date"] == "2026-11-02" and "1:3 split worked out" in split[0]["reason"]
    assert price("SPL", date(2026, 12, 29)).value is None  # a preview saves no price
    assert f.commit(d) == {"inserted": 5, "open_differences": 3}
    assert (asset("SPL").asset_class, asset("OLD").asset_class) == ("ETF_US", "EQUITY_US")
    now = price("SPL", date(2026, 12, 29))
    assert (now.value, now.status, now.source_ids) == (D(32), QualityStatus.ESTIMATED, ("indmoney_stmt",))
    a_month_on = datetime(2027, 1, 29, tzinfo=UTC)
    assert price("SPL", a_month_on.date(), a_month_on).status is QualityStatus.STALE

    # the tax report: OLD is explained in full; PART and GONE are named and left alone
    d = f.preview(tax(tmp_path / "tax.xlsx"))
    got = [(r["asset"], r["date"], D(r["quantity"]["value"]), D(r["price"]["value"])) for r in d["rows"]]
    assert got == [("Old Corp", "2024-07-02", D("0.1"), D(30)), ("Old Corp", "2025-04-01", D("0.2"), D(30))]
    assert sum("left out" in w for w in d["warnings"]) == 2
    assert any("Part: left out. $5.00" in w and "explains $2.00" in w for w in d["warnings"])
    assert any("Gone: left out. $5.00" in w and "explains $0.00" in w for w in d["warnings"])
    assert f.commit(d) == {"inserted": 2, "open_differences": 2}

    # nothing is counted twice: the tax report again, or a Trades Report of the earlier years
    d = f.preview(tax(tmp_path / "tax2.xlsx", TAX[:3]))
    assert d["rows"] == [] and not d["can_commit"]
    f.reject(d)
    d = f.preview(trades(tmp_path / "old.xlsx", buy("2024-07-02", "OLD", 0.09, 33), buys=2.97))
    assert (
        d["rows"][0]["status"] == "AMBIGUOUS" and "worked out from the tax report" in d["rows"][0]["reason"]
    )
    f.reject(d)


def test_a_newer_report_refreshes_the_prices(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    f = Flow(client)
    d = f.preview(
        holdings(tmp_path / "new.xlsx", [("SPL", "Another Name", 0.74, 11.1, 17)], day="2027-01-06")
    )
    assert [r["type"] for r in d["rows"]] == ["STATEMENT_HOLDING", "SPLIT"]  # 1:2 this time
    assert asset("SPL").name == "Split Japan Fund"  # a name is filled in once, never changed
    f.commit(d)
    assert price("SPL", date(2027, 1, 6)).value == D(17)
    later = price("OLD", date(2027, 1, 6))
    assert later.value == D(60)
    with session_scope("demo") as db:
        i, count = asset("SPL").id, "SELECT count(*) FROM prices WHERE source_id = 'indmoney_stmt'"
        before = db.execute(text(count)).scalar_one()
        store_statement_price(db, i, date(2027, 1, 6), D(17), d["id"])  # the same price is not saved twice
        assert db.execute(text(count)).scalar_one() == before
        store_statement_price(db, i, date(2027, 1, 7), D(0), d["id"])  # an impossible one is held back
        held = db.execute(
            text("SELECT check_name FROM dq_quarantine WHERE source_id = 'indmoney_stmt'")
        ).all()
    assert [h[0] for h in held] == ["impossible_state"]
    assert price("SPL", date(2027, 1, 7)).value == D(17)


def test_a_price_from_before_a_split_is_not_used_after_it(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    path = tmp_path / "s.csv"
    head = "asset_ref,action_type,ex_date,ratio_from,ratio_to,successor_ref"
    path.write_text(f"{head}\nTICKER:OLD,SPLIT,2027-01-05,1,2,\n")
    client.post(f"/imports/{send(client, path).json()['batch_id']}/commit")
    assert price("OLD", date(2027, 1, 4)).value == D(60)
    after = price("OLD", date(2027, 1, 5))
    assert after.value is None and "before the split or bonus of 2027-01-05" in after.notes[0]


def test_only_the_three_reports_are_taken_there(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    other = book(tmp_path / "x.xlsx", [["asset_ref", "txn_type", "trade_date"], ["A", "BUY", "2026-01-01"]])
    r = send(client, other, only="indmoney")
    assert r.status_code == 422 and "not an INDmoney Trades" in r.text
    assert "not an INDmoney" not in send(client, other).text  # the other form still reads other files
    assert client.post("/assets/load", content=b"x").status_code == 404
    no_sheet = book(tmp_path / "y.xlsx", [["Client PAN:"], ["Financial Year:"], ["US Stocks Summary"]])
    r = send(client, no_sheet, only="indmoney")
    assert r.status_code == 422 and "no sheet 'Schedule FA'" in r.text


def test_a_day_without_a_rate_is_named(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    """No consent is recorded here, so nothing is fetched."""
    d = Flow(client).preview(trades(tmp_path / "n.xlsx", buy("2020-01-02", "NORATE", 1, 3), buys=3))
    assert "no USD/INR rate stored for 2020-01-02" in d["rows"][0]["reason"] and not d["can_commit"]


def test_a_sold_stock_is_not_filled_in(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    f = Flow(client)
    d = f.preview(tax(tmp_path / "sold.xlsx", [("Part Inc.", "2024-07-03", 400, 200, 90)]))
    assert d["rows"] == []  # the latest report no longer lists it


def test_two_indmoney_accounts_need_a_choice(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    from arthashreni.ledger.repository import add_account

    with session_scope("demo") as db:
        add_account(db, platform="INDMONEY", account_kind="BROKER", label="SECOND", currency="USD")
    p = trades(tmp_path / "two.xlsx", buy("2026-05-08", "SPL", 1, 3), buys=3)
    assert send(client, p).status_code == 422
    assert send(client, p, account="SECOND").status_code == 201


@pytest.mark.parametrize(
    ("lots", "units", "want"),
    [
        ([("2026-05-07", "0.1234"), ("2026-06-01", "0.2")], "2.5872", ("1", "8", "2026-12-29")),
        ([("2026-05-07", "0.1"), ("2026-11-02", "0.2")], "0.5", ("1", "3", "2026-11-02")),
        ([("2026-05-07", "3"), ("2026-06-01", "1")], "0.4", ("10", "1", "2026-12-29")),
        ([("2026-05-07", "0.1")], "0.25", None),  # not a whole ratio: units are missing
        ([("2026-05-07", "0.1")], "0.1", None),
        ([("2026-05-07", "1"), ("2026-06-01", "1")], "3", ("1", "2", "2026-06-01")),
        ([("2026-05-07", "1"), ("2026-05-07", "1")], "3", None),  # never between two purchases of a day
        ([("2026-05-07", "1"), ("2026-06-01", "2"), ("2026-07-01", "3")], "12", None),  # two answers
    ],
)
def test_find_split(lots: list[tuple[str, str]], units: str, want: tuple[str, str, str] | None) -> None:
    o = _Open(tuple((date.fromisoformat(d), D(q)) for d, q in lots), D(1))
    got = find_split(o, D(units), date(2026, 12, 29))
    assert got == (None if want is None else (D(want[0]), D(want[1]), date.fromisoformat(want[2])))
