# Runbook (Linux, Ubuntu 22.04)

All commands run from the repository root. `make` clears any outside `PYTHONPATH`
(this machine has ROS Humble on it, whose pytest plugin would otherwise load).

## First-time setup

```bash
git clone <repo> arthashreni && cd arthashreni
bash scripts/db_setup.sh        # once per machine; asks for sudo; writes .env (mode 600)
make install                    # uv sync --frozen + git pre-commit hook
make migrate                    # alembic upgrade head (as artha_owner)
make user                       # create the single local login (password >= 12 chars)
```

Moving to a new clone on the same machine: copy `.env` instead of re-running `db_setup.sh`.

## Run

```bash
make run                        # API on http://127.0.0.1:8000  (docs at /docs)
curl -s http://127.0.0.1:8000/health
```

Login: `POST /auth/login` with `{"username": ..., "password": ...}` sets an HttpOnly cookie and
returns a `csrf_token`; send it as `X-CSRF-Token` on every POST/PUT/PATCH/DELETE.

## Verify

```bash
make verify                     # full acceptance check
make verify-fast                # what the pre-commit hook runs
```

Tests create and drop their own database `arthashreni_test`; they never touch `arthashreni`.

## Backups (ADR-0014)

```bash
uv run arthashreni backup keygen --out ~/arthashreni-backup-identity.txt
#   -> prints the public key; put it in .env as ARTHA_BACKUP_RECIPIENT=age1...
#   -> MOVE the identity file off this machine (USB / password manager). Without it no backup can be read.
make backup                     # data/backups/arthashreni-<UTC>.tar.age (mode 600)
make restore-test               # no key needed: dump -> scratch DB -> compare row counts -> drop
uv run arthashreni backup restore data/backups/<file>.tar.age \
    --identity /path/to/identity.txt [--target-db NAME] [--data-out DIR] [--no-keep]
```

`restore` never writes to the main database. To replace the main database after a disaster, restore
into a new name, check it, then (as the postgres superuser) rename databases.

## Ledger and imports (Phase 2)

```bash
make migrate                                  # applies 0002_ledger (ledger, imports, lots, reconciliation)
uv run arthashreni demo seed                  # loads demo/portfolio/ into the DEMO dataset (safe to re-run)
uv run arthashreni ledger holdings            # units per account and asset
uv run arthashreni reconcile report           # every statement holding vs the ledger
```

Setting up your own data (DEMO or, after the Phase 4 gate, REAL):

```bash
uv run arthashreni account add KITE --platform ZERODHA_KITE --kind BROKER
uv run arthashreni asset add EQUITY_IN "Some Co" INR IN --isin INE000A01010 --ticker SOMECO --mic XNSE
uv run arthashreni account load accounts.csv ; uv run arthashreni asset load assets.csv   # or in bulk
uv run arthashreni import template transactions        # CSV header + example (also: corporate-actions, holdings)
```

Importing a statement (nothing reaches the ledger until you commit):

```bash
uv run arthashreni import file PATH [--account LABEL] [--as-of YYYY-MM-DD]   # preview; PDFs ask for the password
uv run arthashreni import show BATCH                  # rejected / ambiguous / duplicate rows with reasons
uv run arthashreni import commit BATCH [--accept-skipped]
uv run arthashreni import reject BATCH                # discard; the same file can be imported again
uv run arthashreni import scan | watch                # preview whatever is in data/imports/inbox/ (once / forever)
```

Inbox layout: files that name their own account (CSV templates, CAS) go in `data/imports/inbox/`; Zerodha and INDmoney
exports do not, so put them in a sub-folder named after the account label (`inbox/KITE/tradebook.csv`). PDFs are listed
but imported with `import file` because they need a password.

In the web UI (ADR-0036): Transactions page, "Investment statement" (or "Post office recurring deposit (RD)", or "Mutual fund or demat statement (CAS)" for a CAS PDF with its password, ADR-0046; bank and credit card statements go to the Spending page, ADR-0044). It previews a `.csv` or `.xlsx`; the ledger
changes only when you press "Add … to the ledger".

Post office recurring deposit (ADR-0042): upload its transaction history (`.xls`) in the same place, whichever account
is selected. A newer file adds only the new instalments. It is shown at the money paid in, without interest.

INDmoney US stocks (ADR-0050 to 0052): on the Transactions page, under "US stocks (INDmoney)", upload and add
the Trades (Transactions) Report, then the Holdings Report. Trades Reports of earlier years can follow at any time. Add
the US stocks tax report last, and only when those cannot be had: it estimates the earlier purchases, and the real ones
are held back after it. Nothing else is needed: stocks,
splits and USD/INR rates are set up from the files. Purchases that no file explains stay a difference on the Data
Quality page and block the monthly review until they are resolved or accepted with a reason. Upload a new Holdings
Report to refresh the prices, and after a split: an older price is not used across a split. After these, add the
Dividend Report and the Deposit and Withdrawal Report (ADR-0053), one file per financial year, in any order.

Fixing mistakes never edits history:

```bash
uv run arthashreni ledger correct TXN_ID --reason "keyed wrong units" --set quantity=8 --set net_cash_inr=-80 --set net_cash_orig=-80
uv run arthashreni ledger void TXN_ID --reason "duplicate"
uv run arthashreni reconcile open                       # differences that block the monthly review
uv run arthashreni reconcile accept ID --reason "..."   # only with a recorded reason
```

## Market data and data quality (Phase 3)

Nothing is fetched until you consent per source. In `.env`:

```
ARTHA_CONSENTED_SOURCES=amfi_nav,sbi_tt_archive,fbil_ref,rbi_fbil,tiingo_eod,sec_companyfacts,rss_rbi,rss_sebi,rss_fed   # only the ones you accept
ARTHA_TIINGO_API_KEY=...            # personal key, never committed
ARTHA_SEC_USER_AGENT="Your Name your.email@example.com"   # sent to the SEC only
```

```bash
uv run alembic upgrade head                      # migration 0003
uv run arthashreni demo market                   # DEMO: synthetic prices, NAV, FX, fundamentals (no network)
uv run arthashreni market ingest [--source ID] [--force]   # fetch from consented sources
uv run arthashreni market sources                # health: state, freshness, quota, pending items
uv run arthashreni market price AMFI:900001 --date 2026-11-10    # value + quality status
uv run arthashreni market fx FBIL_REF            # rate type is required (SBI_TT_BUY, FBIL_REF, BROKER_ACTUAL)
uv run arthashreni market import-prices FILE     # manual CSV: asset_ref,valid_at,close,currency,price_type
uv run arthashreni market backfill-us            # a year of US prices; not within an hour of the daily run (Tiingo: 50 requests/hour)
uv run arthashreni market import-fx FILE         # manual FBIL CSV: rate_type,valid_at,rate
uv run arthashreni asset cik TICKER:AAPL 320193  # needed for SEC fundamentals
```

Review queue (a pending item blocks the monthly review, like an unexplained ledger difference):

```bash
uv run arthashreni quarantine list [--all]
uv run arthashreni quarantine accept ID --note "checked on the exchange site"      # keeps the value as a new ok row
uv run arthashreni quarantine correct ID --value 101.5 --note "decimal slip"       # new row with your value
uv run arthashreni quarantine reject ID --note "bad tick"
```

Scheduler (Asia/Kolkata, daily at `ARTHA_INGEST_TIME`, default 20:00):

```bash
uv run arthashreni scheduler catch-up            # run slots missed while the machine was off
uv run arthashreni scheduler run                 # catch up, then run until stopped (systemd user service, ADR-0019)
```

API (login required): `GET /sources/health`, `GET /quarantine`.

Capturing real fixtures (after consent, key and User-Agent are set): run `market ingest --source tiingo_eod --force`, then the same for `sec_companyfacts`; the raw bodies are in `data/raw/<source>/`. A mismatch shows as `SCHEMA_DRIFT` in `quarantine list`. Procedure and the "never commit the key" rule: ADR-0023.

A source that is down shows `failing`; stale data is labelled `stale` with both dates; the rest keeps working. AMFI history
is not available from its daily file: use the CAS or a manual CSV. The FBIL mirror lags about a week, so expect `stale` there.

## Portfolio calculations (Phase 4)

```bash
uv run arthashreni demo seed && uv run arthashreni demo market      # DEMO ledger and prices (no network)
uv run arthashreni portfolio summary [--date 2026-11-10]            # holdings, P&L, income and costs, XIRR / TWR / absolute return, FX attribution
uv run arthashreni portfolio allocation [--date ...]                # weights by class, country, currency, sector, market cap; top-3, HHI; look-through
uv run arthashreni portfolio risk-stats [--date ...]                # volatility, drawdown, correlations, benchmark comparison (last 365 days)
```

API (login required): `GET /portfolio?as_of=YYYY-MM-DD` returns the same, every number as `{value, status, as_of, sources, notes}`.

How to read it: `stale` = newer data was expected and is missing; `estimated` = computed from a partial or approximate input (a holding without a price, a switch without cash, a rate taken from the SBI archive); `missing` = cannot be computed, with the reason beside it. TWR needs a price on every flow date, so it is `missing` for DEMO. A benchmark comparison needs the index registered as an asset (class `ETF_IN`, ticker `NIFTY50TRI`, `SP500TR`, `GOLDINR` or `SILVERINR`, never held) with levels imported by `market import-prices`. Tax is never shown: "tax unavailable" until verified rules exist.

Checks: `uv run python scripts/xirr_oracle.py` (our XIRR vs pyxirr vs LibreOffice), `uv run python tests/golden/derive_calcs.py --check`, `uv run mutmut run` then `uv run python scripts/mutation_gate.py`.

## Budget, risk and the monthly review (Phase 5)

All of this is your own setup and your own decisions. Nothing places, changes or cancels a trade, SIP or mandate.

```
arthashreni budget set 10000 --from 2026-01-01        # one budget for all asset classes
arthashreni sip add AMFI:123456 --account COIN --amount 2000 --day 6 --start 2025-01-01 --platform ZERODHA_COIN
arthashreni sip due                                    # last and this month: RECORDED, WAITING or UPCOMING
arthashreni sip confirm 1 --date 2026-11-06 --units 38.910 --nav 51.3972 --stamp-duty 0.10   # the platform's figures (ADR-0035)
arthashreni reserve add "Cash reserve" --kind CASH_RESERVE
arthashreni context set emergency_fund_inr 400000 --certainty KNOWN   # see `context show` for the fields
arthashreni context import-statement ~/statement.pdf   # proposes income, essentials, EMIs (ADR-0034)
# in ips.json, per-fund bands if all holdings are mutual funds (ADR-0033):
#   "fund_bands": {"AMFI:123456": {"low": "0.2", "high": "0.3"}, ...}
arthashreni ips template > ips.json                    # an example only: the bands are yours
arthashreni ips draft ips.json                         # stored as a DRAFT, never used
arthashreni ips approve 1 --note "why"                 # only you approve
arthashreni risk run --save                            # signals, level, scenarios, new alerts
arthashreni review run                                 # dry run: prints the report, stores nothing
arthashreni review run --commit                        # stores the month once (data/reports/review-YYYY-MM.md)
arthashreni review decide <recommendation id> --decision APPROVE --reason "..." [--line <id>]
arthashreni review close 2026-11-01                    # unallocated money moves to the cash reserve
```

The Plan page does the same in the browser: budget, SIPs, reserves, personal figures, IPS, and the emergency fund from a savings account statement. The Data quality page accepts ledger differences, resolves quarantined items and fetches now (ADR-0041).

Costs: put your platforms' real fees in `config/costs.toml` (`[[schedule]]` tables: platform, asset_class, brokerage_pct, brokerage_flat_inr, fx_markup_pct, transfer_fee_flat_inr, stamp_duty_pct, gst_pct, min_ticket_inr). It holds Zerodha Coin mutual funds and INDmoney US stocks and ETFs (Plan A) today. Anything else you hold is "cost unknown", goes to the cash reserve, and is listed in the monthly review until you add it. `arthashreni demo policy` sets up DEMO budget, SIP, IPS and context (DEMO only). Mainboard IPOs: `ipo add REF --board MAINBOARD --min-lot <from the RHP>`, then `ipo block` / `ipo settle` to record what you did at your broker. The scheduler also runs the daily risk step after the ingest and a draft monthly review from the first BSE trading day of the month (market holidays are skipped); it never approves anything.

Asset attributes the limits need: `arthashreni asset set AMFI:123456 --category DEBT` (EQUITY, HYBRID or DEBT; a debt fund is then not shocked like equity and is not risk money) and `asset set TICKER:XNSE:ABC --theme "Banking"` (the IPS `max_theme` limit applies only to assets that have a theme). Both can also be columns `theme` and `fund_category` in the assets CSV. Unknown means equity, the cautious reading.

Alerts: new, de-duplicated risk alerts raise a desktop notification (`notify-send`, local only). `ARTHA_NOTIFY=off` silences it; `arthashreni scheduler notify-test` sends a test. Email and Telegram are not built: they would send portfolio-derived text off this machine and need your logged consent first.

## Web UI (Phase 6, read-only)

Needs Node 24 and the API running (`make run`). Pages: Overview, Portfolio, Transactions & Imports, Data Quality & Sources, Risk Monitor, Monthly Report. Nothing in the UI changes data.

```
cd apps/web && npm ci
ARTHA_API_URL=http://127.0.0.1:8000 npm run build      # the proxy target is fixed at build time
ARTHA_API_URL=http://127.0.0.1:8000 npm run start      # http://127.0.0.1:3100, sign in with `make user` credentials
npm run dev                                            # development server, same port
npm test                                               # contract, accessibility and read-only tests
UPDATE_UI_FIXTURES=1 uv run pytest tests/test_phase6_contract.py   # regenerate fixtures after an API change
```

## Datasets

`ARTHA_DATASET=demo` (default) or `real`. `real` is refused until `docs/gates/phase-4.approved` exists.
