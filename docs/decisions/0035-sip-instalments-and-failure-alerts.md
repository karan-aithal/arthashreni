# ADR-0035: Expected SIP instalments and failure notifications

Status: Accepted, 2026-12-28 (requested and accepted by the investor). Changes no Part A invariant. Outside the phase plan.

## Context
SIP mandates were recorded (B1), but nothing said whether an instalment had reached the ledger. Quarantined items and failed fetches were visible only to someone who looked.

## Decision
- **An expected instalment is worked out, not stored.** It comes from the mandate and the ledger each time. A ledger row with estimated units would break C6 and A6.
- **Matching:** same asset and account, dated from the due day to 10 days after it (holidays, realisation of funds). A `SIP` row counts whatever its amount. A `BUY` row counts within 1% of the mandate, because Zerodha tradebooks list SIPs as plain buys. The closest pairs match first, and one purchase settles one instalment.
- **`sip confirm` takes the platform's own figures** (units, NAV, date) after a yes. Units x NAV must equal the amount less stamp duty, as for a CAS. The row is stored as `MANUAL_CONFIRMED`. INR assets only.
- **No double counting.** Fingerprints contain the source, so a later statement would not recognise a hand entry. The import preview therefore compares content: same asset, account, date and units, with cash within Rs 1, is DUPLICATE. Same asset, within 10 days and 1% of the cash, is AMBIGUOUS and waits for the investor. A batch previewed before a hand entry was made cannot be committed; it must be imported again.
- **Notifications** go through the existing local desktop channel, with names and counts but no amounts:
  - one reminder per instalment, 3 days after its due day, repeated only until it is delivered;
  - new quarantine items and the first failure of a source (still-pending items are not announced again);
  - a crash of the daily job or its risk check, unless the previous run failed too; a failed monthly review.

## Limits
- Only last month and this month are checked.
- An instalment of an exchange-traded fund, bought in whole units, can differ from the mandate by more than 1% and then stays WAITING.
- If the scheduler itself is not running, nothing is sent.
- A problem notification that cannot be delivered is not repeated; the item stays in `quarantine list` and the health page.

## Consequences
New commands: `arthashreni sip due`, `arthashreni sip confirm`. No migration. `ARTHA_TEST_DB_SUFFIX` lets test runs share the database server.
