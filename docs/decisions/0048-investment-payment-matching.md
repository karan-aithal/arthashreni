# ADR-0048: Investment payments matched to the ledger

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0037, which kept no single payment.

## Context
A SIP can leave the bank and never reach the ledger: a failed order, or a platform statement that was not uploaded. ADR-0035 checks the ledger against the mandates of the last two months only, and never against the bank.

## Decision
- **Payments in the category `investment` are kept one by one:** day, platform and amount, with the month they were read in. The narration and the payee are not kept. No other statement row is stored.
- **Matching is worked out each time, never stored.** It changes nothing in the ledger and never feeds a recommendation.
- **A payment matches one purchase** on the same platform, 0 to 10 days later, within 1% of the amount (the limits of ADR-0035). The closest pairs match first. A payment whose narration names no platform can match any of them.
- **Results:** in the portfolio; waiting (10 days or less old); paid but not in the portfolio; in the portfolio without a payment.
- **A purchase without a payment is reported only when it could have been seen:** every account that has ever paid the platform has a complete month saved for all days in question. Otherwise it is only counted as not checked.
- **Purchases on Zerodha Kite and INDmoney** are not reported as unpaid, because money goes to a balance there first.
- **Older months** hold no single payments. The page names them until their statement is read again.

## Limits
- One payment for several purchases is not split, so both sides are shown as unmatched.
- Two payments of the same amount on the same day cannot be told apart; which fund each one bought is then a guess.
- Only Zerodha and INDmoney are recognised by name. The Post Office RD is not compared.
- It is shown on the Spending page only; no desktop notification is sent.

## Consequences
Migration 0013 adds `spend_investments`. New module `arthashreni.matching`. The category rules decide what is an investment, so a wrong label hides a payment here too.
