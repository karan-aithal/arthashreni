# Architecture Decision Records

Format: Context, Decision, Consequences, Status. Status is `Accepted` (reversible default chosen by the agent, per Part I), `Proposed` (needs investor approval) or `Superseded by ADR-NNNN`.
Changing a Part A invariant requires a `Proposed` ADR and investor approval before any code changes.

| ADR | Title | Status |
| --- | --- | --- |
| 0001 | Stack and repository layout | Accepted |
| 0002 | uv for environments and lockfile | Accepted |
| 0003 | Money, quantity and time representation | Accepted |
| 0004 | DEMO/REAL isolation by PostgreSQL schema | Accepted |
| 0005 | Append-only enforcement in the database | Accepted |
| 0006 | Lots are derived; FIFO consumption | Accepted |
| 0007 | `Measured` type and quality ordering | Accepted |
| 0008 | Bitemporal market data and `as_of` reads | Accepted |
| 0009 | Budget envelope enforced by database constraints | Accepted |
| 0010 | Deterministic confidence formula | Accepted |
| 0011 | No execution capability, enforced structurally | Accepted |
| 0012 | Local single-user authentication | Accepted |
| 0013 | `make verify` implemented as a Python script | Accepted |
| 0014 | Encrypted backups with age public-key encryption | Accepted |
| 0015 | Initial data-source selections | Accepted |
| 0016 | FX rate types and where each is used | Accepted |
| 0017 | Leftover-cash default pending IPS | Accepted (assumption) |
| 0018 | Linux-only target; what git tracks | Accepted |
| 0019 | Scheduler persistence and missed-run recovery | Accepted |
| 0020 | Sovereign Gold Bonds as existing holdings only | Accepted |
| 0021 | Excluded technologies and data scope | Accepted |
| 0022 | Ledger conventions (Phase 2) | Accepted |
| 0023 | Data-quality and ingestion conventions (Phase 3) | Accepted |
| 0024 | Calculation conventions (Phase 4) | Accepted |
| 0025 | Budget, IPS and decision-engine conventions (Phase 5) | Accepted |
| 0026 | Risk engine conventions and provisional thresholds (Phase 5) | Accepted |
| 0027 | PostgreSQL 18 on port 5433 is the project server | Accepted |
| 0028 | Read-only web UI (Phase 6; one fetch button added 2026-12-21) | Accepted |
| 0029 | Phase 5 follow-ups: notifications, holidays, fund category and theme, wider mutation testing | Accepted |
| 0030 | Research conventions: holdings files, news, IPO checklist, claims (Phase 7) | Accepted |
| 0031 | Local LLM layer: LM Studio / llama.cpp, checks and their limits (Phase 8) | Accepted |
| 0032 | Approval workflow in the web UI: store a month, record decisions (Phase 9; amends 0028) | Accepted |
| 0033 | Allocating new money when the portfolio is one asset class (option B: a band per fund) | Accepted |
| 0034 | Personal context from a bank statement PDF: code reads, the investor confirms | Accepted |
| 0035 | Expected SIP instalments and failure notifications | Accepted |
| 0036 | Statement upload in the web UI (amends 0028) | Accepted |
| 0037 | Spend tracking from bank statements: monthly totals only (amends 0028, extends 0034) | Accepted |
| 0038 | Personal context and IPS setup in the web UI (amends 0028) | Accepted |
| 0039 | Daily headlines from official news feeds (amends 0030) | Accepted |
| 0040 | Explanation by the local model after the monthly draft (extends 0031) | Accepted |
| 0041 | Routine changes and the emergency fund in the web UI (amends 0028) | Accepted |
| 0042 | Recurring deposits in the portfolio (extends 0036, 0041) | Accepted |
| 0043 | SBI Card statements in spend tracking (amends 0037) | Accepted |
| 0044 | Named banks and cards, and separate upload sections (amends 0036, 0037, 0043) | Accepted |
| 0045 | Duplicate checks when a file is uploaded (amends 0036, 0037, 0038, 0041) | Accepted |
| 0046 | CAS PDF upload in the web UI (amends 0036) | Accepted |
| 0047 | Monthly income and savings rate (extends 0037) | Accepted |
| 0048 | Investment payments matched to the ledger (amends 0037) | Accepted |
| 0049 | Plan figures suggested from saved statements (extends 0037, 0038) | Accepted |
| 0050 | Real INDmoney Trades and Holdings Reports (V15) | Accepted |
| 0051 | US stock prices from the INDmoney Holdings Report (amends 0050) | Accepted |
| 0052 | US stocks from three INDmoney files alone (amends 0050) | Accepted |
| 0053 | INDmoney dividends and deposits (amends 0052) | Accepted |
| 0054 | Changed reports, and the costs of US stocks (extends 0045, 0053) | Accepted |
| 0055 | The newest FBIL rate from RBI's home page (extends 0016) | Accepted |
| 0056 | US price history and splits (extends 0023, 0026) | Accepted |
| 0057 | US purchases against an index fund (extends 0024) | Accepted |
| 0058 | Small holdings and the risk level (amends 0026) | Accepted |
| 0059 | Dense desk UI (amends 0028) | Accepted |
