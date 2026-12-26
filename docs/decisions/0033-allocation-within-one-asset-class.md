# ADR-0033: Allocating new money when the portfolio is one asset class

Status: **Accepted: option B**, 2026-12-26 (investor's choice). Changes no Part A invariant.

As built: the IPS field `fund_bands`, keyed by ISIN or `AMFI:<code>`, shares of the whole portfolio, inside the `MF` class band. A fund with a band is judged by that band instead of the class midpoint; the class band's upper limit still applies. A fund with no band gets nothing and the review says so. `max_monthly_mix_change` now also counts moves between funds. A fund above its band by more than the breach margin is flagged for review, never sold. Cooldown stays class-based, and the daily risk signals do not yet report fund band breaches. There is no workaround or screen for the cash reserve choice.

## The problem
The engine gives new money only to a holding whose asset class is below the midpoint of its IPS band (`policy/decision.py`). All mutual funds are one class, `MF`. If every holding is a mutual fund, `MF` is 100% of the portfolio, a midpoint can never exceed 100%, and no fund ever qualifies.

Checked by running the engine on an invented portfolio of five mutual funds: with an `MF` band of 0–100%, and again with 100–100%, it produced no buy line. The budget stays unallocated, whatever the IPS says.

A second limit applies to both options: the engine only ranks funds you **already hold**. A band for something you do not own (gold, debt) does not cause a first purchase. You make that first purchase yourself and import it.

There is no workaround today. Choosing a fund to buy from the cash reserve exists in the engine but has no command or screen.

## Option A: bands on groups within mutual funds
Give each fund a group, and let the IPS set a band per group.

- **A1, group by the existing fund category** (EQUITY, HYBRID, DEBT). Reuses `asset set --category`. It does **not** solve the current case: if all held funds are equity funds, they are still one group. It helps only once you hold a debt or hybrid fund.
- **A2, group by a label you choose** (for example small cap, flexi cap, index, large and mid cap). Solves the current case. You label each fund once.

| For | Against |
| --- | --- |
| You think in styles, not in single schemes | A new field and band type in the IPS |
| A new fund in a group needs no IPS change | A wrong or missing label silently changes the result, so unlabelled funds must block allocation |
| Survives switching funds | Says nothing about how to split money between two funds in one group (the advisory score and name decide) |

## Option B: a target band per fund
The IPS lists each fund with a low and high share, for example fund X 20–30%.

| For | Against |
| --- | --- |
| Solves the current case directly, no labels | Every new or replaced fund needs a new IPS version |
| You decide exactly where money goes | Easy to turn the IPS into a shopping list; it says less about your risk |
| Smallest change: one more band type next to asset class, country and currency | Fund bands must add up consistently with class bands, which needs validation |

## What both need
- Validation that the new bands can add up to 100% across your holdings.
- A rule for a holding with no band or label: recommend nothing for it and say why.
- `ips template`, the Plan page, the data model and property tests (B7) updated; old IPS versions stay valid.
- `max_monthly_mix_change` (default 5%) still caps how much moves in one month.

## Recommendation
**B**, if you hold about five funds and change them rarely: it is the smaller change and there is nothing to label. **A2** if you expect to switch or add funds often. This is a judgement about upkeep, not about returns, and it is not investment advice.

## Decision needed
Choose B, A2, or neither (keep the current behaviour and decide amounts yourself).
