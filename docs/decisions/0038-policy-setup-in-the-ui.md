# ADR-0038: Personal context and IPS setup in the web UI

Status: Accepted, 2026-12-28 (requested by the investor). Changes no Part A invariant. Amends ADR-0028.

## Context
Context and IPS were set only in the CLI. The investor asked to do it, and to upload files, in the browser.

## Decision
- **Same code as the CLI.** `context set`, `context import-statement`, `ips draft` and `ips approve` have HTTP equivalents under `/policy`, with session and CSRF token.
- **Nothing is chosen for the investor.** Bands start empty. No example numbers are filled in.
- **Approval stays the investor's act** (B5): a separate button on the stored draft, a required note and a confirmation. Saving a draft never approves it.
- **A bank statement only fills the form.** The figures are stored when the investor saves them, marked as estimates. Payees are labelled on the Spending page or in the CLI; the page does not ask.
- **An IPS file** is loaded into the form in the browser, then validated like a typed one. Unknown rule names and asset classes are refused.

## Consequences
The Plan page now writes. Payee labels given on the Spending page are not used here; this reads `config/bank_payees.toml`, as the CLI does.
