"""US purchases against one index fund, the share of chip stocks, and what sending money cost (ADR-0057).

Everything is in the currency of the holdings (USD) except the deposits, which are in INR.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from arthashreni.analytics.series import Series
from arthashreni.analytics.valuation import HoldingValue, from_ledger
from arthashreni.dq.measured import (
    Measured,
    QualityStatus,
    day_stamp,
    exact,
    m_div,
    m_mul,
    m_sub,
    m_sum,
    missing,
    with_status,
)
from arthashreni.ledger.types import ZERO, LotResult, TxnRow, TxnType

INDEX_TICKER = "VTI"  # the whole US market in one fund; its closes come with the daily US prices
MAX_GAP = timedelta(
    days=5
)  # a purchase on a day without a close uses the last one before it, this old at most

# Companies whose main business is making chips, chip designs or the machines for them. Kept by hand: no free
# source of sectors is connected. Funds that hold chip stocks (QTUM, EWY, SMH) are not in it.
CHIP_TICKERS = frozenset({
    "ADI", "AMAT", "AMD", "ARM", "ASML", "AVGO", "INTC", "KLAC", "LRCX", "MCHP", "MRVL", "MU",
    "NVDA", "NXPI", "ON", "QCOM", "SNDK", "TSM", "TXN",
})  # fmt: skip


@dataclass(frozen=True)
class IndexComparison:
    index: str
    purchases: int  # open purchases compared
    left_out: int  # open purchases without a close of the index or a price of the holding
    since: date | None  # the first purchase compared
    cost: Measured[Decimal]
    value: Measured[Decimal]
    index_value: Measured[Decimal]  # the same money, put in the index on the same days
    picks_return: Measured[Decimal]
    index_return: Measured[Decimal]
    difference: Measured[Decimal]  # picks minus index


@dataclass(frozen=True)
class GroupShare:
    names: tuple[str, ...]
    share: Measured[Decimal]  # of the value of all US holdings
    group_return: Measured[Decimal]
    rest_return: Measured[Decimal]


@dataclass(frozen=True)
class DepositCosts:
    deposits: int
    unrated: int  # conversions on days without a reference rate
    sent_inr: Measured[Decimal]
    tax_inr: Measured[Decimal]
    tax_share: Measured[Decimal]
    margin_inr: Measured[Decimal]  # paid above the reference rate
    margin_share: Measured[Decimal]


@dataclass(frozen=True)
class Picks:
    comparison: IndexComparison
    chips: GroupShare
    deposits: DepositCosts


def _tidy(m: Measured[Decimal], day: date | None = None) -> Measured[Decimal]:
    """Each note once. `day` replaces the as-of of a result that rests on older, settled prices."""
    return replace(m, notes=tuple(dict.fromkeys(m.notes)), as_of=day_stamp(day) if day else m.as_of)


def _gain(value: Measured[Decimal], cost: Measured[Decimal]) -> Measured[Decimal]:
    return _tidy(m_div(m_sub(value, cost), cost))


def _close_on(index: Series, day: date) -> Measured[Decimal] | None:
    near = [m for d, m in index if day - MAX_GAP <= d <= day and m.usable]  # in date order
    return near[-1] if near else None


@exact
def compare_to_index(
    lots: Sequence[LotResult],
    prices: Mapping[int, Measured[Decimal]],
    index: Series,
    index_now: Measured[Decimal],
    day: date,
) -> IndexComparison:
    """Open purchases as they are worth now, against the same money in the index on the same days. Neither
    side counts dividends; the cost includes the fees of the purchase. A purchase that cannot be compared is
    left out of both sides."""
    stamp = day_stamp(day)
    costs: list[Decimal] = []
    values: list[Measured[Decimal]] = []
    others: list[Measured[Decimal]] = []
    days: list[date] = []
    left_out = 0
    for lot in lots:
        if lot.remaining_qty == 0:
            continue
        bought, price = _close_on(index, lot.acquired_on), prices.get(lot.asset_id)
        if bought is None or price is None or not price.usable:
            left_out += 1
            continue
        cost = lot.cost_orig * lot.remaining_cost_inr / lot.cost_inr if lot.cost_inr else ZERO
        costs.append(cost)
        values.append(m_mul(from_ledger(lot.remaining_qty, stamp), price))
        others.append(m_mul(m_div(from_ledger(cost, stamp), bought), index_now))
        days.append(lot.acquired_on)
    if not days:
        gone: Measured[Decimal] = missing(stamp, f"no purchase can be compared with {INDEX_TICKER}")
        return IndexComparison(INDEX_TICKER, 0, left_out, None, gone, gone, gone, gone, gone, gone)
    cost_m = from_ledger(sum(costs, ZERO), stamp)
    value, other = _tidy(m_sum(values, stamp)), _tidy(m_sum(others, stamp), index_now.as_of.date())
    if left_out:
        note = f"{left_out} of {left_out + len(days)} purchases have no price to compare and are left out"
        cost_m, value, other = (with_status(m, QualityStatus.ESTIMATED, note) for m in (cost_m, value, other))
    mine, its = _gain(value, cost_m), _gain(other, cost_m)
    return IndexComparison(
        INDEX_TICKER, len(days), left_out, min(days), cost_m, value, other, mine, its, _tidy(m_sub(mine, its))
    )


@exact
def group_share(
    holdings: Sequence[tuple[str | None, HoldingValue]], group: frozenset[str], day: date
) -> GroupShare:
    """The share and return of the holdings whose ticker is in `group`. A holding without a price makes the
    figures it belongs to missing."""
    inside = [h for t, h in holdings if t in group]
    outside = [h for t, h in holdings if t not in group]

    def total(hs: list[HoldingValue]) -> tuple[Measured[Decimal], Measured[Decimal]]:
        value = m_sum(h.value_local for h in hs)
        return value, from_ledger(sum((h.position.cost_orig for h in hs), ZERO), value.as_of)

    def gain(hs: list[HoldingValue]) -> Measured[Decimal]:
        return _gain(*total(hs)) if hs else missing(day_stamp(day), "no such holding")

    share = (
        _tidy(m_div(m_sum(h.value_local for h in inside), total([*inside, *outside])[0]))
        if holdings
        else missing(day_stamp(day), "no US holdings")
    )
    names = tuple(sorted({h.position.asset.name for h in inside}))
    return GroupShare(names, share, gain(inside), gain(outside))


@exact
def deposit_costs(
    txns: Sequence[TxnRow], reference: Mapping[date, Measured[Decimal]], day: date
) -> DepositCosts:
    """Tax and exchange-rate margin of the money sent to accounts that convert it to another currency.
    `reference` has the reference rate of each conversion day."""
    stamp = day_stamp(day)
    rows = [t for t in txns if t.trade_date <= day]
    bought = [t for t in rows if t.effective_type is TxnType.FX_CONVERSION and t.net_cash_orig > 0]
    abroad = {t.account_id for t in bought}
    sent = [t.net_cash_inr for t in rows if t.account_id in abroad and t.effective_type is TxnType.DEPOSIT]
    # tax on a holding, such as US tax on a dividend, names its asset
    tax = [
        -t.net_cash_inr
        for t in rows
        if t.account_id in abroad and t.effective_type is TxnType.TAX and t.asset_id is None
    ]
    sent_m, tax_m = from_ledger(sum(sent, ZERO), stamp), from_ledger(sum(tax, ZERO), stamp)
    rated = [(t, r) for t in bought if (r := reference.get(t.trade_date)) is not None and r.usable]
    unrated = len(bought) - len(rated)
    if not rated:
        gone: Measured[Decimal] = missing(stamp, "no conversion with a reference rate")
        return DepositCosts(len(sent), unrated, sent_m, tax_m, _tidy(m_div(tax_m, sent_m)), gone, gone)
    paid = from_ledger(sum((abs(t.net_cash_inr) for t, _ in rated), ZERO), stamp)
    fair = m_sum((m_mul(from_ledger(t.net_cash_orig, stamp), r) for t, r in rated), stamp)
    margin = _tidy(m_sub(paid, fair), max(t.trade_date for t, _ in rated))
    if unrated:
        note = f"{unrated} of {len(bought)} conversions have no reference rate and are left out"
        margin = with_status(margin, QualityStatus.ESTIMATED, note)
    return DepositCosts(
        len(sent), unrated, sent_m, tax_m, _tidy(m_div(tax_m, sent_m)), margin, _tidy(m_div(margin, paid))
    )
