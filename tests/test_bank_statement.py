"""Bank statement import (ADR-0034): code reads the rows, the running balance proves them, the investor confirms.

Every statement here is invented."""

from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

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


def test_nothing_is_recorded_without_a_yes(tmp_path: Path, ledger_db: str) -> None:
    from arthashreni.cli import app
    from arthashreni.db.session import session_scope
    from arthashreni.policy import store as pstore

    pdf = str(_pdf(tmp_path / "s.pdf", LINES))
    runner = CliRunner()
    said_no = runner.invoke(app, ["context", "import-statement", pdf], input="n\n")
    assert said_no.exit_code == 0 and "Nothing recorded" in said_no.output
    with session_scope("demo") as db:
        assert "take_home_income_inr" not in pstore.load_context(db)
    yes = runner.invoke(app, ["context", "import-statement", pdf], input="y\n")
    assert yes.exit_code == 0, yes.output
    with session_scope("demo") as db:
        saved = pstore.load_context(db)["essential_expenses_inr"]
    assert (saved.value, saved.certainty.value) == ("20000.00", "ASSUMED")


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
