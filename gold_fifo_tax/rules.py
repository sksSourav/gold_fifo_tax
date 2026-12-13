"""Indian capital-gains rules that apply to physical gold (unlisted asset).

Two regimes exist, selected by the **transfer (sale) date**:

* Sales before 23 July 2024: long-term if held more than 36 months; LTCG taxed
  at 20% with indexation (Cost Inflation Index).
* Sales on or after 23 July 2024 (Finance (No. 2) Act, 2024): long-term if held
  more than 24 months; LTCG taxed at 12.5% without indexation.

Short-term gains are taxed at the seller's slab rate and are not computed here.
Surcharge, the 4% health & education cess (applied in ``ltcg_tax``) and loss
set-off rules beyond what ``summarise`` documents are the user's responsibility.

Not covered: gold ETFs/funds, Sovereign Gold Bonds, and other listed or
market-linked instruments, which follow different holding periods and rates.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

INDEXATION_CUTOFF = date(2024, 7, 23)
CESS_RATE = Decimal("0.04")


@dataclass(frozen=True)
class Regime:
    name: str
    long_term_after_months: int  # long-term only if held MORE than this many months
    ltcg_rate: Decimal
    indexation: bool


REGIME_PRE_JUL_2024 = Regime(
    name="pre-23-Jul-2024", long_term_after_months=36, ltcg_rate=Decimal("0.20"), indexation=True
)
REGIME_POST_JUL_2024 = Regime(
    name="post-23-Jul-2024", long_term_after_months=24, ltcg_rate=Decimal("0.125"), indexation=False
)


def regime_for_sale(sale_date: date) -> Regime:
    """Return the tax regime that applies to a sale on ``sale_date``."""
    return REGIME_PRE_JUL_2024 if sale_date < INDEXATION_CUTOFF else REGIME_POST_JUL_2024


def add_months(d: date, months: int) -> date:
    """Add calendar months to a date, clamping the day to the month's length."""
    index = d.month - 1 + months
    year = d.year + index // 12
    month = index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def whole_months_between(start: date, end: date) -> int:
    """Number of complete calendar months from ``start`` to ``end`` (0 if end < start)."""
    if end < start:
        return 0
    months = (end.year - start.year) * 12 + (end.month - start.month)
    while months > 0 and add_months(start, months) > end:
        months -= 1
    while add_months(start, months + 1) <= end:
        months += 1
    return months


def is_long_term(buy_date: date, sell_date: date, regime: Regime) -> bool:
    """True if the holding period strictly exceeds the regime's threshold."""
    return sell_date > add_months(buy_date, regime.long_term_after_months)


def ltcg_tax(net_gain: Decimal, rate: Decimal) -> Decimal:
    """Tax on a net long-term gain (excludes surcharge). Losses give zero tax."""
    if net_gain <= 0:
        return Decimal("0")
    return net_gain * rate * (Decimal("1") + CESS_RATE)
