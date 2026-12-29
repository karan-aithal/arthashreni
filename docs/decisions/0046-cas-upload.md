# ADR-0046: CAS PDF upload in the web UI

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0036, which kept CAS PDFs in the command line.

## Decision
- **Own section on the Transactions page** for the CAS of CAMS, KFintech, NSDL and CDSL. It uses the same preview, duplicate checks (ADR-0045) and approval as every other file.
- **The password** is typed for each upload, sent in a header to this computer's own server (never in an address, which is logged), used for that one read, and not stored. The field is cleared after a successful read.
- **New folios, demat accounts and funds are set up from the statement** at preview, like a recurring deposit (ADR-0042). Folio and demat numbers are kept masked. This also applies on the command line.
- **A demat holding that is not registered is rejected**, because the statement does not say whether it is a share, an ETF or a fund.
- **Two folios that look the same once masked block the file**, because their units would be mixed.

## Limits
- Funds held through Coin are already in the ledger under the demat account. If a CAS lists them under a folio, their rows are held back, and a file with such rows cannot be added from the page.
- The reader (`casparser`) has been tested here with invented data only, not with a real CAS.
