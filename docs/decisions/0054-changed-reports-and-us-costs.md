# ADR-0054: Changed reports, and the costs of US stocks

Status: Accepted, 2026-12-30 (requested and accepted by the investor). Changes no Part A invariant. Extends ADR-0045 and ADR-0053. No migration.

## Context
The investor uploads reports that overlap, such as one per financial year and one for all time. An unchanged row was already skipped. A row whose figures changed between two reports was not recognised, so a dividend with revised tax would have been added a second time. US purchases had no fee entry, so their cost was unknown.

## Decision
- **A changed row waits.** When an earlier file of the same source already gave a transaction of that type for the same account, stock and day, a row with other figures is AMBIGUOUS and the file cannot be added. This holds only when the earlier file was read at least two days after the trade day: a report made during the day can still grow. Rows typed by hand are left out, since a second entry for one day is intended there. The check runs in the preview and again when the batch is added.
- **After adding a file, the message names the holdings that differ** and says that they concern the whole ledger, not that file.
- **INDmoney Plan A in `config/costs.toml`:** 0.25% brokerage plus 18% GST, 1.2% conversion (the upper end of what INDmoney states) and 45 rupees GST per deposit. The GST follows Federal Bank's published schedule (0.18%, at least 45 rupees, up to 1 lakh), which is 18% of the taxable value in CGST rule 32. The flat 45 holds up to 25,000 rupees, above the monthly budget. Federal Bank does not publish its rate margin for INDmoney.
- **Tax lines are shown for reading only,** beside the US upload, with their source and how far they are checked. `config/tax_rules.yaml` is still not created: C7 takes rules from official sources only, and the Income Tax Department's site refuses automated reading. Only the 25% US dividend rate is confirmed (IRS treaty table 1).

## Consequences
At these costs a US purchase always exceeds the 1% limit of the cost rule (B4), whatever its size. The review keeps new money for US stocks in the reserve, as it did while the cost was unknown, but now gives the real reason. The investor can change the limit in the IPS.
