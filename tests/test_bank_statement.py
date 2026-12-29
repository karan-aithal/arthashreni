"""Bank statement import (ADR-0034): code reads the rows, the running balance proves them, the investor confirms.

Every statement here is invented."""

import csv
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from typer.testing import CliRunner

from arthashreni.ai import label
from arthashreni.ingestion import bank

D = Decimal

LINES = [
    "DEMO BANK statement of account",
    "Opening Balance 10,000.00",
    "Date Description Debit Credit Balance",
    "01/10/2026 NEFT SALARY DEMO CORP 50,000.00 60,000.00",
    "03/10/2026 RENT OCTOBER 15,000.00 45,000.00",
    "05/10/2026 ACH LOAN EMI DEMO 5,000.00 40,000.00",
    "09/10/2026 PREMIUM COFFEE SHOP 500.00 39,500.00",
    "01/11/2026 NEFT SALARY DEMO CORP 50,000.00 89,500.00",
    "03/11/2026 RENT NOVEMBER 15,000.00 74,500.00",
    "05/11/2026 ACH LOAN EMI DEMO 5,000.00 69,500.00",
    "Closing Balance 69,500.00",
]


def test_rows_are_read_and_the_direction_comes_from_the_balance() -> None:
    rows = bank.parse(LINES).rows
    assert len(rows) == 7
    assert rows[0].amount == D("50000.00") and rows[1].amount == D("-15000.00")


def test_a_newest_first_statement_reads_the_same() -> None:
    newest_first = [*LINES[:3], *reversed(LINES[3:-1]), LINES[-1]]
    assert bank.parse(newest_first).rows == bank.parse(LINES).rows


@pytest.mark.parametrize(
    "broken",
    [
        [*LINES[:4], *LINES[5:]],  # a row is missing
        [*LINES[:-2], LINES[-1]],  # the last row is missing: only the closing balance can tell
        [line.replace("15,000.00 45,000.00", "1,500.00 45,000.00") for line in LINES],  # a misread amount
    ],
)
def test_a_statement_that_does_not_add_up_is_rejected(broken: list[str]) -> None:
    with pytest.raises(bank.StatementError):
        bank.parse(broken)


def test_without_an_opening_balance_the_first_row_only_sets_the_balance() -> None:
    parsed = bank.parse([LINES[0], *LINES[3:]])
    assert len(parsed.rows) == 6 and any("first row" in n for n in parsed.notes)


def test_monthly_figures_come_from_the_rows_and_words_match_whole() -> None:
    figures = bank.summarise(bank.parse(LINES), bank.load_rules(Path("no-such-file")))
    assert figures.months == 2
    assert figures.proposed == {
        "take_home_income_inr": D("50000.00"),
        "essential_expenses_inr": D("20000.00"),  # rent and EMI: the emergency fund must cover both
        "loans_emi_inr": D("5000.00"),
    }
    assert [d for d, _ in figures.unmatched] == ["PREMIUM COFFEE SHOP"]  # "premium" is not "emi"


def test_a_figure_with_no_matching_row_is_not_proposed(tmp_path: Path) -> None:
    rules = tmp_path / "bank_rules.toml"
    rules.write_text('[rules]\nessential = ["coffee"]\n')
    figures = bank.summarise(bank.parse([*LINES[:4], "Closing Balance 60,000.00"]), bank.load_rules(rules))
    assert set(figures.proposed) == {"take_home_income_inr"}  # no zero is invented for the others


def _pdf(path: Path, lines: list[str]) -> Path:
    """A one-page PDF with one text line per row, written by hand so no PDF writer is needed."""
    text = "".join(f"1 0 0 1 40 {780 - 16 * i} Tm ({line}) Tj " for i, line in enumerate(lines))
    stream = f"BT /F1 10 Tf {text}ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    path.write_bytes(out.encode("ascii"))
    return path


def test_the_text_of_a_pdf_is_read_line_by_line(tmp_path: Path) -> None:
    assert bank.parse(bank.read_lines(_pdf(tmp_path / "s.pdf", LINES))).rows == bank.parse(LINES).rows


def test_nothing_is_recorded_without_a_yes(
    tmp_path: Path, ledger_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from arthashreni import cli_policy
    from arthashreni.cli import app
    from arthashreni.db.session import session_scope
    from arthashreni.policy import store as pstore

    monkeypatch.setattr(cli_policy, "PROJECT_ROOT", tmp_path)  # never the investor's own config
    monkeypatch.setattr(label, "suggest", lambda model, entries, log: {0: "essential"})
    (tmp_path / "config").mkdir()
    pdf = str(_pdf(tmp_path / "s.pdf", LINES))
    runner = CliRunner()
    said_no = runner.invoke(
        app, ["context", "import-statement", pdf], input="\nn\n"
    )  # Enter takes the model's label
    assert said_no.exit_code == 0 and "Nothing recorded" in said_no.output
    with session_scope("demo") as db:
        assert "take_home_income_inr" not in pstore.load_context(db)
    yes = runner.invoke(app, ["context", "import-statement", pdf], input="y\n")
    assert yes.exit_code == 0, yes.output
    with session_scope("demo") as db:
        saved = pstore.load_context(db)["essential_expenses_inr"]
    assert (saved.value, saved.certainty.value) == ("20250.00", "ASSUMED")  # the confirmed payee is counted


def test_amounts_pushed_onto_a_later_line_still_make_one_row() -> None:
    statement = bank.parse(
        [
            "01/06/26 UPI-FIRST 0000000000000001 01/06/26 100.00 900.00",
            "02/06/26 UPI-LONG",
            "NARRATION-PART",
            "0000000000000002 02/06/26 50.00 850.00",
            "UPI-TRAILING",
            "03/06/26 UPI-NEXT 0000000000000003 03/06/26 25.00 825.00",
        ]
    )
    assert [r.amount for r in statement.rows] == [Decimal("-50.00"), Decimal("-25.00")]
    assert "NARRATION-PART" in statement.rows[0].description
    assert "UPI-TRAILING" in statement.rows[0].description


def test_repeating_payments_are_placed_without_any_word() -> None:
    def rows(month: int) -> list[tuple[str, int]]:
        return [
            (f"0{month}: NEFT CR-DEMO0000001-ACME WORKS-X", 80000),
            ("UPI-LANDLORD PERSON-a@bank", -20000),
            ("ACH D- DEMOFIN-REF", -7000),
            ("UPI-CHAI STALL-b@bank", -20),
            ("UPI-CHAI STALL-b@bank", -30),
            ("UPI-CHAI STALL-b@bank", -40),
            (f"UPI-SHOP{month}-c@bank", -900),
        ]

    lines, balance = ["Opening Balance 0.00"], Decimal(0)
    for month in (6, 7, 8):
        for text, amount in rows(month):
            balance += amount
            lines.append(f"01/0{month}/2026 {text.split(': ')[-1]} {abs(amount)}.00 {balance:.2f}")
    statement = bank.parse(lines)
    rules = bank.load_rules(Path("no-such-file"))
    figures = bank.summarise(statement, rules)
    assert {(f.category, f.payee) for f in figures.detected} == {
        ("salary", "ACMEWORKS"),
        ("emi", "DEMOFIN"),
        ("essential", "LANDLORDPERSON"),
    }
    assert figures.proposed == {
        "take_home_income_inr": D("80000.00"),
        "essential_expenses_inr": D("27000.00"),
        "loans_emi_inr": D("7000.00"),
    }
    ignored = bank.summarise(statement, {**rules, "ignore": ("landlord person",)})
    assert ignored.proposed["essential_expenses_inr"] == D("7000.00")


def test_csv_and_xlsx_exports_go_through_the_same_balance_check(tmp_path: Path) -> None:
    table: list[list[object]] = [
        ["Account statement"],
        ["Txn Date", "Description", "Debit", "Credit", "Balance"],
        ["2026-06-01", "Opening Balance", "", "", "1,000.00"],
        ["2026-06-02", "UPI-SHOP-a@bank", "100.00", "", "900.00"],
        ["2026-06-03", "NEFT CR-X-ACME-Y", "", 500, "1,400.00 Cr"],
        ["", "Total", "100.00", "500.00", ""],
    ]
    path = tmp_path / "s.csv"
    with path.open("w", newline="") as f:
        csv.writer(f).writerows(table)
    book = openpyxl.Workbook()
    for row in table:
        book.active.append(row)
    book.save(tmp_path / "s.xlsx")
    for name in ("s.csv", "s.xlsx"):
        statement = bank.parse(bank.read_lines(tmp_path / name))
        assert [r.amount for r in statement.rows] == [D("-100.00"), D("500.00")]


def test_sbi_summary_below_the_rows_gives_both_balances(tmp_path: Path) -> None:
    def read(brought_forward: str, closing: str) -> bank.Statement:
        table = [
            ["Statement From  :  01-01-2026  to  31-01-2026"],
            ["Date", "Details", "Ref No/Cheque No", "Debit", "Credit", "Balance"],
            ["02/01/2026", " WDL TFR   UPI/DR/1/SHOP\n A", "", "90.00", "", "910.00"],
            ["05/01/2026", " DEP TFR   UPI/CR/2/X", "", "", "500.00", "1410.00"],
            ["Statement Summary"],
            ["Brought Forward (\u20b9)", "Dr Count", "Cr Count", "Total Debits (\u20b9)", "Total Credits (\u20b9)",
             "Closing Balance (\u20b9)"],
            [brought_forward, "1", "1", "90.00", "500.00", closing],
            ["Please do not share your PIN"],
        ]  # fmt: skip
        path = tmp_path / "sbi.csv"
        with path.open("w", newline="") as f:
            csv.writer(f).writerows(table)
        return bank.parse(bank.read_lines(path))

    # the first row counts too, because the balance before it is known
    assert [r.amount for r in read("1,000.00CR", "1,410.00CR").rows] == [D("-90.00"), D("500.00")]
    for wrong in (("999.00CR", "1,410.00CR"), ("1,000.00CR", "1,400.00CR"), ("", "1,410.00CR")):
        with pytest.raises(bank.StatementError):
            read(*wrong)


def test_icici_export_with_zeros_and_other_tables_around_the_rows(tmp_path: Path) -> None:
    def read(second: str) -> bank.Statement:
        path = tmp_path / "icici.CSV"
        path.write_text(
            "ACCOUNT TYPE,A/C. BALANCE (I), FIXED DEPOSITS (LINKED) BAL. (II), TOTAL BALANCE (I+II), NOMINATION\n"
            "Savings A/c XXXXXXXX0001,1410.00,0.00,1410.00,Not Registered\n\n"
            "DATE,MODE,PARTICULARS,DEPOSITS,WITHDRAWALS,BALANCE\n"
            "01-09-2026,,B/F,0,0,1000.00\n"
            "02-09-2026,,UPI/SHOP/a@b/Paid via C,0,90,910.00\n"
            f"{second}\n\n"
            "REWARD POINTS SUMMARY\n"
            "SAVINGS ACCOUNT NUMBER,LINKED PAYBACK NUMBER,My Savings REWARD, DEBIT CARD,POINTS BALANCE*\n\n"
            "ACCOUNT TYPE, ACCOUNT NUMBER, MICR CODE, IFS CODE, NAME OF NOMINEE*, NAME OF MANDATE HOLDER\n"
            "Savings,XXXXXXXX0001,000000000,TEST0000001,-,\n"
        )
        return bank.parse(bank.read_lines(path))

    good = read("30-09-2026,CMS TRANSACTION,CMS/ SALARY,500,0,1410.00")
    assert [r.amount for r in good.rows] == [D("-90.00"), D("500.00")]
    for wrong in ("30-09-2026,,CMS/ SALARY,five,0,1410.00", "30-09-2026,,CMS/ SALARY,500,0,1400.00"):
        with pytest.raises(bank.StatementError):
            read(wrong)


@pytest.mark.parametrize(
    ("narration", "name"),
    [
        ("WDL TFR UPI/DR/123456789012/DEMO SHO/YESB/paytm.x/Paid", "DEMOSHO"),
        ("UPI/Demo Shop/demo@bank/Paid via C/AXIS BANK/123456/ACDb44a8d3c", "DEMOSHOP"),
        ("UPI/Demo Shop/demo@bank/Paid via C/AXIS BANK/654321/YCD99f1e2", "DEMOSHOP"),
        ("MMT/IMPS/123456789012/Rent/DEMO PERSON/HDFC0000001", "DEMOPERSON"),
        ("MMT/IMPS/123456789012/DEMO PERSON/HDFC0000001", "DEMOPERSON"),
        ("UPI-LAND LORD-a@bank", "LANDLORD"),
    ],
)
def test_one_payee_has_one_name_whatever_the_payment_code(narration: str, name: str) -> None:
    assert bank.payee(narration) == name


def test_a_word_wrapped_by_sbi_is_whole_again(tmp_path: Path) -> None:
    path = tmp_path / "s.csv"
    with path.open("w", newline="") as f:
        csv.writer(f).writerows(
            [["Date", "Details", "Debit", "Credit", "Balance"], ["01/06/2026", "Opening Balance", "", "", "50.00"],
             ["02/06/2026", " WDL TFR   UPI/DR/1/Indian C/HDFC/zero\n dha.ic", "10.00", "", "40.00"]]
        )  # fmt: skip
    [row] = bank.parse(bank.read_lines(path)).rows
    assert row.description == "WDL TFR UPI/DR/1/Indian C/HDFC/zerodha.ic"


def test_confirmed_payees_are_placed_and_not_asked_again(tmp_path: Path) -> None:
    statement = bank.parse(["Opening Balance 1,000.00", "01/06/2026 UPI-LAND LORD-a@bank 400.00 600.00"])
    rules = bank.load_rules(Path("no-such-file"))
    (question,) = bank.questions(statement, rules)
    assert (question.payee, question.total) == ("LANDLORD", D("400.00"))
    path = tmp_path / "payees.toml"
    bank.save_payees(path, {question.payee: "essential"})
    known = bank.with_payees(rules, bank.load_payees(path))
    assert bank.questions(statement, known) == []
    assert bank.summarise(statement, known).proposed == {"essential_expenses_inr": D("400.00")}
