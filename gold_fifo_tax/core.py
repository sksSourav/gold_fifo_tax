"""Transaction loading, FIFO lot matching and per-financial-year summaries.

Input CSV columns (case-insensitive, extra columns ignored):

    Date        dd/mm/yyyy, dd-mm-yyyy, or yyyy-mm-dd
    Type        B (buy) or S (sell)
    Quantity    grams (any positive decimal)
    TotalCost   buys: total purchase cost incl. making/GST/other charges
                sells: net sale proceeds after selling expenses

Matching is chronological: each sale consumes the oldest lots held on that
date (buys on the same day are available to sales on that day). A sale can
never match a purchase made after it.
"""

from __future__ import annotations

import csv
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Deque, Dict, Iterable, List, Optional, Sequence, Tuple

from .cii import CII_TABLE, cii_for_fy, fy_label, fy_start_year
from .rules import (
    REGIME_POST_JUL_2024,
    REGIME_PRE_JUL_2024,
    Regime,
    is_long_term,
    ltcg_tax,
    regime_for_sale,
    whole_months_between,
)

PAISE = Decimal("0.01")
DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%B-%Y",
)


class InsufficientHoldingsError(ValueError):
    """Raised when a sale exceeds the quantity held at the time of sale."""


@dataclass(frozen=True)
class Transaction:
    trade_date: date
    kind: str  # "B" or "S"
    quantity: Decimal
    amount: Decimal
    line: int = 0


@dataclass(frozen=True)
class Match:
    """One portion of a sale matched against one purchase lot."""

    buy_date: date
    sell_date: date
    quantity: Decimal
    buy_rate: Decimal
    sell_rate: Decimal
    holding_months: int
    long_term: bool
    regime: str
    indexed: bool
    sale_value: Decimal
    cost: Decimal
    indexed_cost: Decimal
    gain: Decimal
    financial_year: str

    @property
    def gain_type(self) -> str:
        return "LTCG" if self.long_term else "STCG"


@dataclass(frozen=True)
class FYSummary:
    financial_year: str
    stcg: Decimal  # net short-term gain / (loss); taxed at slab rates
    ltcg_indexed: Decimal  # net LTCG on pre-23-Jul-2024 sales (20% with indexation)
    ltcg_flat: Decimal  # net LTCG on post-23-Jul-2024 sales (12.5%, no indexation)
    estimated_ltcg_tax: Decimal  # incl. 4% cess, excl. surcharge


# --------------------------------------------------------------------------- #
# Parsing / loading
# --------------------------------------------------------------------------- #

def parse_date(text: str, line: int = 0) -> date:
    value = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    where = f"line {line}: " if line else ""
    raise ValueError(f"{where}unrecognised date {text!r}")


def _parse_decimal(text: str, line: int, field: str) -> Decimal:
    cleaned = text.strip().replace(",", "").replace("₹", "").replace("Rs.", "").strip()
    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        raise ValueError(f"line {line}: {field} is not a number: {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"line {line}: {field} must be finite")
    return value


def load_transactions(path: str) -> List[Transaction]:
    """Read and validate a transactions CSV."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError("transactions file is empty")
        headers = {h.strip().lower(): h for h in reader.fieldnames}
        required = ("date", "type", "quantity", "totalcost")
        missing = [c for c in required if c not in headers]
        if missing:
            raise ValueError(f"missing column(s): {', '.join(missing)}")

        transactions: List[Transaction] = []
        for line_no, row in enumerate(reader, start=2):
            def field(key: str) -> str:
                return (row.get(headers[key]) or "").strip()

            if None in row:  # more fields than header: an unquoted comma in a value
                raise ValueError(
                    f"line {line_no}: too many fields; wrap values containing commas in double quotes"
                )
            if not any(field(k) for k in required):
                continue  # blank line

            kind_raw = field("type").upper()
            kind = {"BUY": "B", "SELL": "S"}.get(kind_raw, kind_raw)
            if kind not in ("B", "S"):
                raise ValueError(f"line {line_no}: Type must be B or S, got {field('type')!r}")

            quantity = _parse_decimal(field("quantity"), line_no, "Quantity")
            if quantity <= 0:
                raise ValueError(f"line {line_no}: Quantity must be positive")

            amount = _parse_decimal(field("totalcost"), line_no, "TotalCost")
            if amount < 0 or (kind == "B" and amount == 0):
                raise ValueError(f"line {line_no}: TotalCost must be positive for buys and non-negative for sells")

            transactions.append(
                Transaction(
                    trade_date=parse_date(field("date"), line_no),
                    kind=kind,
                    quantity=quantity,
                    amount=amount,
                    line=line_no,
                )
            )
    return transactions


# --------------------------------------------------------------------------- #
# FIFO matching
# --------------------------------------------------------------------------- #

@dataclass
class _Lot:
    buy_date: date
    remaining: Decimal
    unit_cost: Decimal


def _q(value: Decimal) -> Decimal:
    return value.quantize(PAISE, rounding="ROUND_HALF_UP")


def fifo_match(
    transactions: Sequence[Transaction],
    cii_table: Optional[Dict[int, int]] = None,
) -> Tuple[List[Match], List[str]]:
    """Match every sale against the oldest available purchase lots.

    Returns ``(matches, warnings)``. Raises ``InsufficientHoldingsError`` if any
    sale exceeds the quantity held on that date.
    """
    table = CII_TABLE if cii_table is None else cii_table
    warnings: List[str] = []
    ordered = sorted(transactions, key=lambda t: (t.trade_date, 0 if t.kind == "B" else 1, t.line))

    lots: Deque[_Lot] = deque()
    matches: List[Match] = []
    warned_pre_2001 = False

    for t in ordered:
        if t.kind == "B":
            lots.append(_Lot(t.trade_date, t.quantity, t.amount / t.quantity))
            continue

        regime: Regime = regime_for_sale(t.trade_date)
        sell_unit_price = t.amount / t.quantity
        to_sell = t.quantity
        available = sum((lot.remaining for lot in lots), Decimal(0))
        if available < to_sell:
            raise InsufficientHoldingsError(
                f"line {t.line}: sale of {t.quantity} g on {t.trade_date} exceeds "
                f"{available} g held at that date"
            )

        while to_sell > 0:
            lot = lots[0]
            take = min(to_sell, lot.remaining)
            long_term = is_long_term(lot.buy_date, t.trade_date, regime)
            indexed = long_term and regime.indexation

            sale_value = _q(sell_unit_price * take)
            cost = _q(lot.unit_cost * take)
            if indexed:
                buy_fy = fy_start_year(lot.buy_date)
                if buy_fy < 2001 and not warned_pre_2001:
                    warnings.append(
                        "Purchases before 1-Apr-2001 use CII base 100; the FMV-on-1-Apr-2001 "
                        "rule is not applied. Check these lots manually."
                    )
                    warned_pre_2001 = True
                cii_buy = cii_for_fy(buy_fy, table)
                cii_sell = cii_for_fy(fy_start_year(t.trade_date), table)
                indexed_cost = _q(cost * cii_sell / cii_buy)
            else:
                indexed_cost = cost

            matches.append(
                Match(
                    buy_date=lot.buy_date,
                    sell_date=t.trade_date,
                    quantity=take,
                    buy_rate=_q(lot.unit_cost),
                    sell_rate=_q(sell_unit_price),
                    holding_months=whole_months_between(lot.buy_date, t.trade_date),
                    long_term=long_term,
                    regime=regime.name,
                    indexed=indexed,
                    sale_value=sale_value,
                    cost=cost,
                    indexed_cost=indexed_cost,
                    gain=sale_value - indexed_cost,
                    financial_year=fy_label(t.trade_date),
                )
            )

            lot.remaining -= take
            to_sell -= take
            if lot.remaining == 0:
                lots.popleft()

    return matches, warnings


def remaining_holdings(transactions: Iterable[Transaction]) -> List[Tuple[date, Decimal, Decimal]]:
    """Open lots after all transactions: list of (buy_date, grams, cost_for_those_grams)."""
    ordered = sorted(transactions, key=lambda t: (t.trade_date, 0 if t.kind == "B" else 1, t.line))
    lots: Deque[_Lot] = deque()
    for t in ordered:
        if t.kind == "B":
            lots.append(_Lot(t.trade_date, t.quantity, t.amount / t.quantity))
            continue
        to_sell = t.quantity
        while to_sell > 0 and lots:
            lot = lots[0]
            take = min(to_sell, lot.remaining)
            lot.remaining -= take
            to_sell -= take
            if lot.remaining == 0:
                lots.popleft()
    return [(lot.buy_date, lot.remaining, _q(lot.unit_cost * lot.remaining)) for lot in lots]


# --------------------------------------------------------------------------- #
# Summaries
# --------------------------------------------------------------------------- #

def summarise(matches: Iterable[Match]) -> List[FYSummary]:
    """Aggregate matches per financial year, netting within each category.

    Losses are netted within a category; no carry-forward is modelled.
    Short-term losses are netted against short-term gains only, and the
    LTCG tax is computed on each LTCG rate bucket separately.
    """
    buckets: Dict[str, Dict[str, Decimal]] = {}
    for m in matches:
        b = buckets.setdefault(
            m.financial_year,
            {"stcg": Decimal(0), "indexed": Decimal(0), "flat": Decimal(0)},
        )
        if not m.long_term:
            b["stcg"] += m.gain
        elif m.indexed:
            b["indexed"] += m.gain
        else:
            b["flat"] += m.gain

    summaries = []
    for fy in sorted(buckets):
        b = buckets[fy]
        tax = (
            ltcg_tax(b["indexed"], REGIME_PRE_JUL_2024.ltcg_rate)
            + ltcg_tax(b["flat"], REGIME_POST_JUL_2024.ltcg_rate)
        )
        summaries.append(
            FYSummary(
                financial_year=fy,
                stcg=_q(b["stcg"]),
                ltcg_indexed=_q(b["indexed"]),
                ltcg_flat=_q(b["flat"]),
                estimated_ltcg_tax=_q(tax),
            )
        )
    return summaries


def compute(path: str, cii_table: Optional[Dict[int, int]] = None):
    """Convenience pipeline: load a CSV and return ``(matches, summaries, warnings)``."""
    transactions = load_transactions(path)
    matches, warnings = fifo_match(transactions, cii_table)
    return matches, summarise(matches), warnings
