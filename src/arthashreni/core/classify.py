"""Which assets count as equity-oriented and as risk money. One definition for scenarios and policy.

A mutual fund whose category is DEBT is neither. An unknown category (None) or HYBRID is treated as equity-
oriented: overstating risk is the safe error, and the investor can set the category (`asset set`).
"""

# every asset class the ledger accepts (the database CHECK of migrations 0002 and 0010)
ASSET_CLASSES = ("MF", "EQUITY_IN", "EQUITY_US", "ETF_IN", "ETF_US", "GOLD_ETF", "SILVER_ETF", "SGB",
                 "DIGITAL_GOLD", "CASH", "RD")  # fmt: skip
EQUITY_CLASSES = frozenset({"EQUITY_IN", "EQUITY_US", "ETF_IN", "ETF_US", "MF"})
RISK_CLASSES = EQUITY_CLASSES | {"SILVER_ETF"}
# no market price, no fees and no extra money: valued at what was paid in (ADR-0042)
AT_COST_CLASSES = frozenset({"RD"})


def is_equity_oriented(asset_class: str, fund_category: str | None = None) -> bool:
    return asset_class in EQUITY_CLASSES and not (asset_class == "MF" and fund_category == "DEBT")


def is_risk_money(asset_class: str, fund_category: str | None = None) -> bool:
    return asset_class in RISK_CLASSES and not (asset_class == "MF" and fund_category == "DEBT")
