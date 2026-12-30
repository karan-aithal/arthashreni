"""Statement upload over HTTP (ADR-0036): preview, commit, reject, and what is refused."""

from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arthashreni.api import imports
from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.ledger.assets import add_asset
from arthashreni.ledger.repository import add_account

pytestmark = pytest.mark.usefixtures("ledger_db")
PASSWORD = "correct horse battery"  # pragma: allowlist secret
HEAD = "symbol,isin,trade_date,exchange,segment,series,trade_type,quantity,price,trade_id"
BUY = "FUND,ZZUPLOADMF01,2026-11-0{n},BSE,MF,,buy,10,100.5,t{n}"


@pytest.fixture(scope="module")
def client(ledger_db: str) -> Any:
    with session_scope("demo") as db:
        add_account(db, platform="ZERODHA_COIN", account_kind="DEMAT", label="COIN")
        add_asset(
            db,
            "demo",
            asset_class="MF",
            name="Upload Fund",
            currency="INR",
            country="IN",
            isin="ZZUPLOADMF01",
        )
    engine = create_engine(get_settings().db_owner_url.get_secret_value())
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO ref.local_user (id, username, password_hash) VALUES (1, 'demo', :h)"),
            {"h": hash_password(PASSWORD)},
        )
    engine.dispose()
    c = TestClient(app)
    assert c.post("/auth/login", json={"username": "demo", "password": PASSWORD}).status_code == 200
    c.headers["X-CSRF-Token"] = c.get("/auth/me").json()["csrf_token"]
    return c


def upload(c: TestClient, *rows: str, name: str = "tradebook.csv", account: str = "COIN") -> Any:
    body = "\n".join([HEAD, *rows]) + "\n"
    return c.post("/imports/preview", params={"name": name, "account": account}, content=body.encode())


def ledger_rows() -> int:
    with session_scope("demo") as db:
        return int(db.execute(text("SELECT count(*) FROM transactions")).scalar_one())


def test_a_preview_changes_nothing_until_it_is_added(client: TestClient) -> None:
    assert client.get("/accounts").json() == ["COIN"]
    r = upload(client, BUY.format(n=1), BUY.format(n=2), name="../../etc/book.csv")
    assert r.status_code == 201, r.text
    batch = r.json()["batch_id"]
    d = client.get(f"/imports/{batch}").json()
    assert (d["file_name"], d["status"], d["new"], d["can_commit"]) == ("book.csv", "PREVIEW", 2, True)
    row = d["rows"][0]
    assert (row["date"], row["type"], row["asset"], row["raw"]) == ("2026-11-01", "BUY", "Upload Fund", None)
    assert (row["quantity"]["value"], row["price"]["value"], row["quantity"]["status"]) == (
        "10",
        "100.5",
        "ok",
    )
    assert row["net_cash_inr"]["value"].startswith("-1005") and ledger_rows() == 0
    # the same file again leads back to the waiting preview
    assert upload(client, BUY.format(n=1), BUY.format(n=2)).json()["batch_id"] == batch
    done = client.post(f"/imports/{batch}/commit")
    assert done.status_code == 200 and done.json() == {"inserted": 2, "open_differences": 0, "differing": []}
    assert ledger_rows() == 2 and client.get(f"/imports/{batch}").json()["can_commit"] is False
    assert client.post(f"/imports/{batch}/commit").status_code == 409  # never twice
    assert client.post(f"/imports/{batch}/reject").status_code == 409


def test_overlapping_rows_are_skipped_and_a_discarded_file_can_return(client: TestClient) -> None:
    before = ledger_rows()
    rows = (BUY.format(n=2), BUY.format(n=3))
    first = upload(client, *rows).json()["batch_id"]
    assert [r["status"] for r in client.get(f"/imports/{first}").json()["rows"]] == ["DUPLICATE", "NEW"]
    assert client.post(f"/imports/{first}/reject").json() == {"status": "REJECTED"}
    again = upload(client, *rows).json()["batch_id"]
    assert again != first and client.post(f"/imports/{again}/commit").json()["inserted"] == 1
    only_old = upload(client, BUY.format(n=3)).json()["batch_id"]
    assert client.get(f"/imports/{only_old}").json()["can_commit"] is False  # nothing new
    assert ledger_rows() == before + 1


def test_the_same_trade_from_another_file_or_account_is_found(client: TestClient) -> None:
    with session_scope("demo") as db:
        add_account(db, platform="ZERODHA_KITE", account_kind="DEMAT", label="OTHER")
        add_account(db, platform="OTHER", account_kind="BANK", label="RD-0001")
    assert client.get("/accounts").json() == ["COIN", "OTHER"]  # a deposit takes no broker file

    def rows(r: Any) -> list[dict[str, Any]]:
        assert r.status_code == 201, r.text
        return list(client.get(f"/imports/{r.json()['batch_id']}").json()["rows"])

    # the wrong account: the row already in the ledger is held back, and nothing can be added
    wrong = upload(client, BUY.format(n=1), BUY.format(n=7), account="OTHER")
    held, new = rows(wrong)
    assert (held["status"], new["status"]) == ("AMBIGUOUS", "NEW") and "under account COIN" in held["reason"]
    assert client.post(f"/imports/{wrong.json()['batch_id']}/commit").status_code == 409

    # the CSV template with the same purchase twice: the ledger holds one of them
    template = "trade_date,txn_type,asset_ref,account,quantity,price\n" + (
        "2026-11-01,BUY,ZZUPLOADMF01,COIN,10,100.5\n" * 2
    )
    send = {"params": {"name": "t.csv", "account": "COIN"}, "content": template.encode()}
    first, second = rows(client.post("/imports/preview", **send))
    assert (first["status"], second["status"]) == ("DUPLICATE", "NEW") and "another file" in first["reason"]

    # two previews of one new trade: only the first can be added
    late = template[: template.rindex("2026")].replace("11-01", "11-08")
    a = upload(client, BUY.format(n=8))
    b = client.post("/imports/preview", params={"name": "l.csv"}, content=late.encode())
    assert [r["status"] for r in rows(a) + rows(b)] == ["NEW", "NEW"]
    assert client.post(f"/imports/{a.json()['batch_id']}/commit").json()["inserted"] == 1
    refused = client.post(f"/imports/{b.json()['batch_id']}/commit")
    assert refused.status_code == 409 and "added from another file" in refused.json()["detail"]


def test_a_file_with_a_bad_row_is_shown_but_cannot_be_added(client: TestClient) -> None:
    before = ledger_rows()
    batch = upload(client, BUY.format(n=4), BUY.format(n=5).replace("ZZUPLOADMF01", "ZZUNKNOWN001")).json()[
        "batch_id"
    ]
    d = client.get(f"/imports/{batch}").json()
    bad = d["rows"][1]
    assert (
        d["can_commit"] is False
        and bad["status"] == "REJECTED"
        and "ZZUNKNOWN001" in bad["raw"]
        and bad["reason"]
    )
    assert bad["quantity"] is None and client.post(f"/imports/{batch}/commit").status_code == 409
    assert ledger_rows() == before


def test_unusable_uploads_are_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def send(name: str, content: bytes, account: str = "COIN") -> tuple[int, str]:
        r = client.post("/imports/preview", params={"name": name, "account": account}, content=content)
        return r.status_code, r.json()["detail"]

    assert send("notes.txt", b"x")[1].startswith("upload a .csv")
    assert send("x.csv", b"") == (422, "the file is empty")
    assert "unrecognised" in send("x.csv", b"a,b\n1,2\n")[1]
    assert "could not read broken.xlsx" in send("broken.xlsx", b"not a workbook")[1]
    assert "could not read x.csv" in send("x.csv", b"\xff\xfe\x00")[1]
    assert "choose the account" in send("x.csv", f"{HEAD}\n{BUY.format(n=6)}\n".encode(), account="")[1]
    assert client.get("/imports/9999").status_code == 404
    monkeypatch.setattr(imports, "MAX_FILE_BYTES", 5)
    assert send("x.csv", b"123456")[0] == 413


def test_a_cas_pdf_is_read_with_its_password(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from casparser.types import NSDLCASData

    from tests.test_parsers import cas_data, scheme, txn

    typed = "é 1"  # not ASCII, so it must survive the header
    seen: list[str] = []
    data: Any = None

    def fake(path: Any, password: str) -> Any:
        seen.append(password)
        return data

    def send(content: bytes, secret: bool = True) -> Any:
        headers = {"X-Statement-Password": quote(typed)} if secret else {}
        return client.post("/imports/preview", params={"name": "cas.pdf"}, content=content, headers=headers)

    def rows(r: Any) -> list[tuple[str, str]]:
        assert r.status_code == 201, r.text
        found = client.get(f"/imports/{r.json()['batch_id']}").json()["rows"]
        return [(x["status"], x["reason"] or "") for x in found]

    assert "needs its password" in send(b"%PDF", False).json()["detail"]
    assert "not a CAS" in send(b"%PDF junk").json()["detail"]  # the real reader, on a file that is no PDF
    monkeypatch.setattr("arthashreni.ingestion.cas.read_cas", fake)

    # a new folio and a new fund are set up from the statement
    fund = {"isin": "ZZCASNEWMF01", "close": "10.000"}
    first = txn("2026-10-05", "PURCHASE_SIP", "500.00", "10.000", "50.0000")
    data = cas_data([{**scheme([first], **fund), "scheme": "New Fund - Direct Plan", "amfi": "999001"}],
                    statement_period={"from": "01-Oct-2026", "to": "31-Oct-2026"})  # fmt: skip
    r = send(b"%PDF one")
    assert seen == [typed] and rows(r) == [("NEW", ""), ("NEW", "")]
    assert client.post(f"/imports/{r.json()['batch_id']}/commit").json() == {
        "inserted": 2, "open_differences": 0, "differing": [],
    }  # fmt: skip
    with session_scope("demo") as db:
        asset = db.execute(
            text("SELECT name, fund_house, mf_plan, amfi_code FROM ref.assets WHERE isin = 'ZZCASNEWMF01'")
        ).one()
        kept = db.execute(text("SELECT b::text FROM import_batches b")).scalars().all()
        kept += db.execute(text("SELECT r::text FROM transaction_imports_raw r")).scalars().all()
    assert tuple(asset) == ("New Fund - Direct Plan", "Demo AMC", "DIRECT", "999001")
    assert not any(typed in k or "1234567" in k for k in kept)  # neither the password nor the full folio
    assert "FOLIO-*****6789" not in client.get("/accounts").json()  # a tradebook cannot belong to a folio

    # next month's statement repeats the first purchase
    second = txn("2026-11-05", "PURCHASE_SIP", "500.00", "10.000", "50.0000")
    data = cas_data([{**scheme([first, second], isin="ZZCASNEWMF01"), "scheme": "New Fund - Direct Plan"}],
                    statement_period={"from": "01-Oct-2026", "to": "30-Nov-2026"})  # fmt: skip
    assert [s for s, _ in rows(send(b"%PDF two"))] == ["DUPLICATE", "NEW", "NEW"]

    # a purchase the broker's file already brought in is held back, not counted twice
    coin = txn("2026-11-01", "PURCHASE", "1005.00", "10.000", "100.5000")
    data = cas_data([scheme([coin], close="10.000", isin="ZZUPLOADMF01")])
    status, why = rows(send(b"%PDF three"))[0]
    assert status == "AMBIGUOUS" and "under account COIN" in why

    # a demat statement sets up its account, but not a holding of unknown kind
    owner = {"name": "o", "PAN": "AAAAA0000A"}  # pragma: allowlist secret
    data = NSDLCASData.model_validate({
        "accounts": [{"name": "x", "type": "CDSL", "dp_id": "12000000", "client_id": "00004321", "folios": 1,
                      "balance": "0", "owners": [owner], "bonds": [],
                      "equities": [{"isin": "ZZUNKNOWN009", "num_shares": "1", "price": "1", "value": "1"}],
                      "mutual_funds": [{"isin": "ZZUPLOADMF01", "balance": "5", "nav": "1", "value": "5"}]}],
        "statement_period": {"from": "01-Nov-2026", "to": "30-Nov-2026"}, "file_type": "CDSL",
        "investor_info": {"name": "n", "email": "e", "address": "a", "mobile": "m"},
    })  # fmt: skip
    assert [s for s, _ in rows(send(b"%PDF four"))] == ["REJECTED", "NEW"]
    assert "DEMAT-************4321" in client.get("/accounts").json()


def test_every_write_needs_a_session_and_its_csrf_token(client: TestClient) -> None:
    paths = ("/imports/preview?name=x.csv", "/imports/1/commit", "/imports/1/reject")
    for path in paths:
        assert TestClient(app).post(path, content=b"x").status_code == 401
        assert client.post(path, content=b"x", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert (
        TestClient(app).get("/imports/1").status_code == TestClient(app).get("/accounts").status_code == 401
    )
