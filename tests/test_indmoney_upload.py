"""US stocks from the web UI (ADR-0050): stock list, rates, Trades Report, split, Holdings Report."""

from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.ingestion.sources.ingest import backfill_fx
from tests.test_import_api import client  # noqa: F401
from tests.test_indmoney_reports import holdings, trades

pytestmark = pytest.mark.usefixtures("ledger_db")
LIST = "asset_class,name,currency,country,isin,amfi_code,ticker,exchange_mic\nEQUITY_US,Us Test,USD,US,,,UST,XNAS\n"
BUY = ["2026-05-07", "UST", "Buy", 0.012345679, 250, 3.08641975, 0.01, "FILLED", "X"]
MORE = ["2026-06-02", "UST", "Buy", 0.01, 200, 2, 0.01, "FILLED", "X"]


def send(c: TestClient, path: Path, **params: str) -> Any:
    return c.post("/imports/preview", params={"name": path.name, **params}, content=path.read_bytes())


def test_us_stocks_from_an_empty_start(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def rows(path: Path, **params: str) -> tuple[int, dict[str, Any]]:
        r = send(client, path, **params)
        assert r.status_code == 201, r.text
        d = client.get(f"/imports/{r.json()['batch_id']}").json()
        return d["id"], d

    first = trades(tmp_path / "t1.xlsx", BUY)
    # the only account to choose from is Coin's; the report goes to INDmoney all the same
    batch, d = rows(first, account="COIN")
    assert [r["status"] for r in d["rows"]] == ["REJECTED"] and "TICKER:UST" in d["rows"][0]["reason"]
    client.post(f"/imports/{batch}/reject")

    assert client.post("/assets/load", content=LIST.encode()).json() == {"added": 1}
    assert client.post("/assets/load", content=LIST.encode()).json() == {"added": 0}
    batch, d = rows(first)
    assert "no USD/INR rate stored for 2026-05-07" in d["rows"][0]["reason"] and not d["can_commit"]
    client.post(f"/imports/{batch}/reject")

    asked: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        return httpx.Response(
            200,
            json=[
                {"date": day, "base": "USD", "quote": "INR", "rate": rate}
                for day, rate in (("2026-05-07", 90.1), ("2026-06-01", 90.2))
            ],
        )

    monkeypatch.setenv("ARTHA_CONSENTED_SOURCES", "fbil_ref")
    get_settings.cache_clear()
    try:
        runs = backfill_fx("demo", date(2026, 6, 5), date(2026, 5, 1), transport=httpx.MockTransport(answer))
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert [(r.status, r.stored) for r in runs] == [("OK", 2)]
    assert [(u.params["from"], u.params["to"]) for u in asked] == [("2026-05-01", "2026-06-05")]

    batch, d = rows(first)
    assert d["can_commit"] and d["rows"][0]["net_cash_inr"]["value"] == "-278.9856"
    assert client.post(f"/imports/{batch}/commit").json() == {"inserted": 1, "open_differences": 0}
    # a newer report repeats the old trades
    batch, d = rows(trades(tmp_path / "t2.xlsx", BUY, MORE, buys=5.09, fees=0.02))
    assert [r["status"] for r in d["rows"]] == ["DUPLICATE", "NEW"]
    client.post(f"/imports/{batch}/commit")

    split = tmp_path / "splits.csv"
    split.write_text(
        "asset_ref,action_type,ex_date,ratio_from,ratio_to,successor_ref\nTICKER:XNAS:UST,SPLIT,2026-10-09,1,3,\n"
    )
    batch, _ = rows(split)
    assert client.post(f"/imports/{batch}/commit").json()["inserted"] == 1
    batch, d = rows(holdings(tmp_path / "h.xlsx", 0.067037037), account="COIN")
    assert client.post(f"/imports/{batch}/commit").json()["open_differences"] == 0

    with session_scope("demo") as db:
        found = db.execute(
            text(
                """SELECT DISTINCT a.label, a.platform, t.fx_rate_type FROM transactions t
                   JOIN accounts a ON a.id = t.account_id WHERE t.currency = 'USD'"""
            )
        ).all()
    assert [tuple(f) for f in found] == [("INDmoney US stocks", "INDMONEY", "FBIL_REF")]


def test_a_missing_unit_in_the_ledger_is_reported(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    p = holdings(tmp_path / "later.xlsx", 0.5)
    batch = send(client, p).json()["batch_id"]
    # the same day is already saved with other units, so the investor has to look
    d = client.get(f"/imports/{batch}").json()
    assert [r["status"] for r in d["rows"]] == ["AMBIGUOUS"] and not d["can_commit"]


@pytest.mark.parametrize(
    "body",
    [
        b"name,currency\nX,USD\n",
        LIST.replace("EQUITY_US", "SHARE").replace("UST", "NEW").encode(),
        b"\xff\xfe\x00",
    ],
    ids=["columns", "class", "not text"],
)
def test_a_bad_stock_list_adds_nothing(client: TestClient, body: bytes) -> None:  # noqa: F811
    def count() -> int:
        with session_scope("demo") as db:
            return int(db.execute(text("SELECT count(*) FROM ref.assets")).scalar_one())

    before = count()
    assert client.post("/assets/load", content=body).status_code == 422
    assert count() == before


def test_rates_need_a_session_a_sane_date_and_consent(client: TestClient) -> None:  # noqa: F811
    path = "/sources/usd-inr/backfill"
    assert TestClient(client.app).post(path, params={"since": "2026-01-01"}).status_code == 401
    assert client.post("/assets/load", content=b"x", headers={"X-CSRF-Token": "no"}).status_code == 403
    assert client.post(path, params={"since": "1990-01-01"}).status_code == 422
    assert client.post(path, params={"since": "2999-01-01"}).status_code == 422
    r = client.post(path, params={"since": "2026-01-01"})
    assert [x["status"] for x in r.json()] == ["SKIPPED"]


def test_two_indmoney_accounts_need_a_choice(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    from arthashreni.ledger.repository import add_account

    with session_scope("demo") as db:
        add_account(db, platform="INDMONEY", account_kind="BROKER", label="SECOND", currency="USD")
    p = trades(tmp_path / "x.xlsx", BUY, MORE, MORE, buys=7.09, fees=0.03)
    assert send(client, p).status_code == 422
    assert send(client, p, account="SECOND").status_code == 201
