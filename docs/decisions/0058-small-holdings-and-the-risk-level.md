# ADR-0058: Small holdings and the risk level

Status: Accepted, 2026-12-31. The investor asked for this change. Changes no Part A invariant. Amends the count rule of ADR-0026.

## Context
The level counts signals, and every holding brings one for its fall from the peak. With 30 US holdings and a year of prices (ADR-0056), nine small ones together worth under 3% of the portfolio were at Severe. Two are enough for Severe Stress, so the level described the number of small positions, not the risk of the portfolio.

## Decision
- **A holding worth at least 5% of the portfolio counts alone**, as before (`counts_alone_share` in `config/risk_thresholds.toml`, provisional and not backtested like the other thresholds).
- **Smaller holdings count once, together.** Their signal has the worst level at which the holdings that fell that far, or further, add up to 5% of the portfolio.
- **Unknown weight counts alone.** A holding without a usable value cannot be called small.
- **Nothing is hidden.** Every fall keeps its own signal, level, alert and veto. The Risk page lists the small ones that do not count alone, and the monthly report says how many there are.

## Limits
- The weight is today's value, so a holding that has fallen far weighs less than it did.
- Weights use the holdings that have a usable value.
- A new alert for each small holding still appears on the first run that sees its fall.
- Levels stored before this change are not recalculated.
